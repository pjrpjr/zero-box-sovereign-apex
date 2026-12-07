// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/// @title ZeroBoxFlashArb
/// @notice Zero-capital atomic Aave V3 flash-loan arbitrage executor for Base Mainnet (chainId 8453).
/// @dev Enforces strict router allowlisting, reentrancy locking, exact allowance reset,
///      atomic net-profit invariant after Aave V3 flash premium, and automatic treasury sweep.

interface IERC20 {
    function balanceOf(address account) external view returns (uint256);
    function approve(address spender, uint256 amount) external returns (bool);
    function transfer(address to, uint256 amount) external returns (bool);
}

interface IAaveV3Pool {
    function flashLoanSimple(
        address receiverAddress,
        address asset,
        uint256 amount,
        bytes calldata params,
        uint16 referralCode
    ) external;

    function FLASHLOAN_PREMIUM_TOTAL() external view returns (uint128);
}

interface IFlashLoanSimpleReceiver {
    function executeOperation(
        address asset,
        uint256 amount,
        uint256 premium,
        address initiator,
        bytes calldata params
    ) external returns (bool);
}

contract ZeroBoxFlashArb is IFlashLoanSimpleReceiver {
    /// @notice Canonical Base Mainnet Aave V3 Pool address.
    address public constant BASE_AAVE_V3_POOL = 0xA238Dd80C259a72e81d7e4664a9801593F98d1c5;
    /// @notice Canonical Base Mainnet native USDC address.
    address public constant BASE_USDC = 0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913;
    /// @notice Canonical Base Mainnet WETH address.
    address public constant BASE_WETH = 0x4200000000000000000000000000000000000006;

    IAaveV3Pool public immutable aavePool;
    address public owner;
    address public pendingOwner;
    address public treasury;

    uint256 private _reentrancyState;
    uint256 private constant _UNLOCKED = 1;
    uint256 private constant _LOCKED = 2;

    uint256 private _activePreBalance;
    bool private _flashActive;

    mapping(address => bool) public approvedRouters;

    struct SwapLeg {
        address router;
        address tokenIn;
        uint256 amountIn; // 0 = use full current contract balance of tokenIn
        bytes callData;
    }

    struct ArbRouteParams {
        uint256 minNetProfit;
        uint256 deadline;
        SwapLeg[] legs;
    }

    error Unauthorized();
    error ZeroAddress();
    error ReentrancyBlocked();
    error DeadlineExpired(uint256 deadline, uint256 currentTimestamp);
    error InvalidFlashCaller(address caller, address initiator);
    error EmptyRoute();
    error RouterNotApproved(address router);
    error SwapLegFailed(uint256 legIndex, bytes returnData);
    error InsufficientArbProfit(uint256 balanceAfter, uint256 requiredMinimum);
    error SafeTransferFailed(address token);
    error SafeApproveFailed(address token);

    event FlashArbExecuted(
        address indexed asset,
        uint256 principal,
        uint256 aavePremium,
        uint256 netProfit,
        address indexed treasuryRecipient,
        uint256 legsExecuted
    );
    event RouterApprovalUpdated(address indexed router, bool approved);
    event TreasuryUpdated(address indexed previousTreasury, address indexed newTreasury);
    event OwnershipTransferStarted(address indexed previousOwner, address indexed newOwner);
    event OwnershipTransferred(address indexed previousOwner, address indexed newOwner);

    modifier onlyOwner() {
        if (msg.sender != owner) revert Unauthorized();
        _;
    }

    modifier nonReentrant() {
        if (_reentrancyState == _LOCKED) revert ReentrancyBlocked();
        _reentrancyState = _LOCKED;
        _;
        _reentrancyState = _UNLOCKED;
    }

    constructor(address _aavePool, address _treasury, address[] memory _initialRouters) {
        address poolAddr = _aavePool == address(0) ? BASE_AAVE_V3_POOL : _aavePool;
        if (_treasury == address(0)) revert ZeroAddress();
        aavePool = IAaveV3Pool(poolAddr);
        owner = msg.sender;
        treasury = _treasury;
        _reentrancyState = _UNLOCKED;

        uint256 len = _initialRouters.length;
        for (uint256 i = 0; i < len; ++i) {
            address r = _initialRouters[i];
            if (r == address(0)) revert ZeroAddress();
            approvedRouters[r] = true;
            emit RouterApprovalUpdated(r, true);
        }
    }

    /// @notice Update allowlisted DEX router status (Uniswap V3, Aerodrome, Balancer, etc.).
    function setRouterApproval(address router, bool approved) external onlyOwner {
        if (router == address(0)) revert ZeroAddress();
        approvedRouters[router] = approved;
        emit RouterApprovalUpdated(router, approved);
    }

    /// @notice Update sovereign treasury recipient for net arbitrage profits.
    function setTreasury(address newTreasury) external onlyOwner {
        if (newTreasury == address(0)) revert ZeroAddress();
        address prev = treasury;
        treasury = newTreasury;
        emit TreasuryUpdated(prev, newTreasury);
    }

    /// @notice Initiate 2-step ownership transfer.
    function transferOwnership(address newOwner) external onlyOwner {
        if (newOwner == address(0)) revert ZeroAddress();
        pendingOwner = newOwner;
        emit OwnershipTransferStarted(owner, newOwner);
    }

    /// @notice Complete 2-step ownership transfer.
    function acceptOwnership() external {
        if (msg.sender != pendingOwner) revert Unauthorized();
        address prev = owner;
        owner = pendingOwner;
        pendingOwner = address(0);
        emit OwnershipTransferred(prev, owner);
    }

    /// @notice Initiate a zero-capital Aave V3 atomic flash-loan arbitrage across allowlisted DEX legs.
    /// @param asset ERC-20 asset to borrow (e.g., Base Mainnet USDC).
    /// @param principal Borrowed flash-loan notional in asset smallest units.
    /// @param route Encoded swap legs, deadline, and minimum required net profit in `asset`.
    function executeFlashArb(
        address asset,
        uint256 principal,
        ArbRouteParams calldata route
    ) external onlyOwner nonReentrant returns (uint256 netProfit) {
        if (asset == address(0)) revert ZeroAddress();
        if (route.legs.length == 0) revert EmptyRoute();
        if (block.timestamp > route.deadline) {
            revert DeadlineExpired(route.deadline, block.timestamp);
        }

        uint256 preBal = IERC20(asset).balanceOf(address(this));
        _activePreBalance = preBal;
        _flashActive = true;

        bytes memory encoded = abi.encode(route);
        aavePool.flashLoanSimple(address(this), asset, principal, encoded, 0);

        _flashActive = false;
        uint256 postBal = IERC20(asset).balanceOf(address(this));
        uint256 requiredPost = preBal + route.minNetProfit;
        if (postBal < requiredPost) {
            revert InsufficientArbProfit(postBal, requiredPost);
        }

        netProfit = postBal - preBal;
        if (netProfit > 0) {
            _safeTransfer(asset, treasury, netProfit);
        }

        uint256 premiumBps = uint256(aavePool.FLASHLOAN_PREMIUM_TOTAL());
        uint256 estPremium = (principal * premiumBps) / 10_000;
        emit FlashArbExecuted(asset, principal, estPremium, netProfit, treasury, route.legs.length);
    }

    /// @notice Aave V3 `flashLoanSimple` callback executing atomic swap legs and repayment approval.
    function executeOperation(
        address asset,
        uint256 amount,
        uint256 premium,
        address initiator,
        bytes calldata params
    ) external override returns (bool) {
        if (msg.sender != address(aavePool) || initiator != address(this) || !_flashActive) {
            revert InvalidFlashCaller(msg.sender, initiator);
        }

        ArbRouteParams memory route = abi.decode(params, (ArbRouteParams));
        if (block.timestamp > route.deadline) {
            revert DeadlineExpired(route.deadline, block.timestamp);
        }

        uint256 legCount = route.legs.length;
        if (legCount == 0) revert EmptyRoute();

        for (uint256 i = 0; i < legCount; ++i) {
            SwapLeg memory leg = route.legs[i];
            if (!approvedRouters[leg.router]) revert RouterNotApproved(leg.router);

            uint256 spendAmount = leg.amountIn;
            if (leg.tokenIn != address(0)) {
                if (spendAmount == 0) {
                    spendAmount = IERC20(leg.tokenIn).balanceOf(address(this));
                }
                _safeApprove(leg.tokenIn, leg.router, 0);
                _safeApprove(leg.tokenIn, leg.router, spendAmount);
            }

            (bool ok, bytes memory ret) = leg.router.call(leg.callData);
            if (!ok) revert SwapLegFailed(i, ret);

            if (leg.tokenIn != address(0)) {
                _safeApprove(leg.tokenIn, leg.router, 0);
            }
        }

        uint256 totalOwed = amount + premium;
        uint256 requiredBeforeRepay = _activePreBalance + totalOwed + route.minNetProfit;
        uint256 currentBalance = IERC20(asset).balanceOf(address(this));
        if (currentBalance < requiredBeforeRepay) {
            revert InsufficientArbProfit(currentBalance, requiredBeforeRepay);
        }

        _safeApprove(asset, address(aavePool), 0);
        _safeApprove(asset, address(aavePool), totalOwed);
        return true;
    }

    /// @notice Recover any residual ERC-20 tokens sent accidentally to the executor.
    function rescueToken(address token, address to, uint256 amount) external onlyOwner nonReentrant {
        if (token == address(0) || to == address(0)) revert ZeroAddress();
        _safeTransfer(token, to, amount);
    }

    /// @notice Recover accidental ETH balance.
    function rescueETH(address payable to) external onlyOwner nonReentrant {
        if (to == address(0)) revert ZeroAddress();
        uint256 bal = address(this).balance;
        (bool ok, ) = to.call{value: bal}("");
        if (!ok) revert SafeTransferFailed(address(0));
    }

    receive() external payable {}

    function _safeTransfer(address token, address to, uint256 amount) private {
        (bool ok, bytes memory data) = token.call(abi.encodeWithSelector(IERC20.transfer.selector, to, amount));
        if (!ok || (data.length != 0 && !abi.decode(data, (bool)))) {
            revert SafeTransferFailed(token);
        }
    }

    function _safeApprove(address token, address spender, uint256 amount) private {
        (bool ok, bytes memory data) = token.call(abi.encodeWithSelector(IERC20.approve.selector, spender, amount));
        if (!ok || (data.length != 0 && !abi.decode(data, (bool)))) {
            revert SafeApproveFailed(token);
        }
    }
}
