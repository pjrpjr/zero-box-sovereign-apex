// SPDX-License-Identifier: MIT
pragma solidity ^0.8.24;

/**
 * @title ZeroBoxOPMVault4626
 * @notice Production ERC-4626 Base Mainnet USDC Performance-Fee Vault for Zero-Box Sovereign Apex (Engine 1 OPM).
 * @dev Implements EIP-4626 tokenized vault standard with:
 *      - Base Mainnet USDC (6 decimals) underlying asset (configurable immutable in constructor)
 *      - 0% management fee (immutable constant)
 *      - 20% High-Water-Mark (HWM) performance fee on net new profits only (configurable <= 30% max)
 *      - Permissionless deposit / mint / withdraw / redeem with explicit reentrancy guard
 *      - Virtual share/asset offset (1e6) mitigating ERC-4626 first-depositor inflation attacks
 *      - Full 512-bit MulDiv rounding conforming strictly to EIP-4626 rounding directions
 *      - Strategist capital deployment hooks with hard deployment cap while keeping idle withdrawals permissionless
 */

interface IERC20 {
    function name() external view returns (string memory);
    function symbol() external view returns (string memory);
    function decimals() external view returns (uint8);
    function totalSupply() external view returns (uint256);
    function balanceOf(address account) external view returns (uint256);
    function allowance(address owner, address spender) external view returns (uint256);
    function approve(address spender, uint256 amount) external returns (bool);
    function transfer(address to, uint256 amount) external returns (bool);
    function transferFrom(address from, address to, uint256 amount) external returns (bool);
}

contract ZeroBoxOPMVault4626 {
    // -------------------------------------------------------------------------
    // Constants & Immutables
    // -------------------------------------------------------------------------

    /// @notice Canonical Base Mainnet USDC contract address.
    address public constant BASE_MAINNET_USDC = 0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913;

    /// @notice Management fee is permanently fixed at 0 bps (0%).
    uint256 public constant MANAGEMENT_FEE_BPS = 0;

    /// @notice Default high-water-mark performance fee: 2,000 bps (20%).
    uint256 public constant DEFAULT_PERFORMANCE_FEE_BPS = 2_000;

    /// @notice Hard upper bound on performance fee: 3,000 bps (30%).
    uint256 public constant MAX_PERFORMANCE_FEE_BPS = 3_000;

    /// @notice Basis points denominator (100% = 10,000 bps).
    uint256 public constant BPS_DENOMINATOR = 10_000;

    /// @notice Fixed-point precision for High-Water-Mark share price (1e27 RAY).
    uint256 public constant RAY = 1e27;

    /// @notice Virtual shares offset (10 ** DECIMALS_OFFSET = 1e6) preventing inflation attacks.
    uint8 public constant DECIMALS_OFFSET = 6;
    uint256 private constant VIRTUAL_SHARES = 1e6;
    uint256 private constant VIRTUAL_ASSETS = 1;

    IERC20 private immutable _ASSET;
    uint8 private immutable _ASSET_DECIMALS;

    string public name;
    string public symbol;

    // -------------------------------------------------------------------------
    // ERC-20 Share State
    // -------------------------------------------------------------------------

    uint256 public totalSupply;
    mapping(address => uint256) public balanceOf;
    mapping(address => mapping(address => uint256)) public allowance;

    // -------------------------------------------------------------------------
    // Vault Governance, Strategy & HWM Performance Fee State
    // -------------------------------------------------------------------------

    address public owner;
    address public pendingOwner;
    address public strategist;
    address public feeRecipient;

    /// @notice Current performance fee in bps (default 2,000 = 20%, max 3,000 = 30%).
    uint256 public performanceFeeBps;

    /// @notice Monotonically non-decreasing High-Water-Mark assets-per-share scaled by 1e27 (RAY).
    /// @dev Accounts for DECIMALS_OFFSET: initial 1 asset per 1e6 shares -> HWM_BASE = 1e21 RAY.
    uint256 public highWaterMarkRay;

    /// @notice Principal currently deployed to whitelisted external execution rails (e.g., Aave V3 / Engine 2).
    uint256 public deployedStrategyAssets;

    /// @notice Max percentage of totalAssets deployable by strategist (default 8,000 bps = 80%, keeping 20% instant liquidity).
    uint256 public maxStrategyAllocationBps;

    /// @notice Emergency deposit pause (NEVER pauses withdraw/redeem of idle liquidity).
    bool public depositsPaused;

    /// @notice Cumulative performance fees crystallized in asset units.
    uint256 public totalPerformanceFeesAssets;

    /// @notice Explicit non-reentrancy status guard (1 = unlocked, 2 = locked).
    uint256 private _reentrancyStatus = 1;

    // -------------------------------------------------------------------------
    // Events (ERC-20, ERC-4626, HWM & Governance)
    // -------------------------------------------------------------------------

    event Transfer(address indexed from, address indexed to, uint256 value);
    event Approval(address indexed owner, address indexed spender, uint256 value);
    event Deposit(address indexed sender, address indexed owner, uint256 assets, uint256 shares);
    event Withdraw(
        address indexed sender,
        address indexed receiver,
        address indexed owner,
        uint256 assets,
        uint256 shares
    );
    event PerformanceFeeCrystallized(
        address indexed feeRecipient,
        uint256 grossProfitAssets,
        uint256 feeAssets,
        uint256 feeShares,
        uint256 previousHwmRay,
        uint256 newHwmRay
    );
    event StrategyDeployed(address indexed strategist, address indexed target, uint256 assets);
    event StrategyReturned(address indexed strategist, uint256 principalReturned, int256 realizedPnl);
    event PerformanceFeeUpdated(uint256 oldFeeBps, uint256 newFeeBps);
    event FeeRecipientUpdated(address indexed oldRecipient, address indexed newRecipient);
    event StrategistUpdated(address indexed oldStrategist, address indexed newStrategist);
    event DepositsPausedUpdated(bool paused);
    event OwnershipTransferStarted(address indexed previousOwner, address indexed newOwner);
    event OwnershipTransferred(address indexed previousOwner, address indexed newOwner);

    // -------------------------------------------------------------------------
    // Custom Errors
    // -------------------------------------------------------------------------

    error ReentrancyGuardReentrantCall();
    error Unauthorized();
    error ZeroAddress();
    error ZeroAmount();
    error DepositsPausedError();
    error ExceedsMaxDeposit(uint256 requested, uint256 maxAllowed);
    error ExceedsMaxMint(uint256 requested, uint256 maxAllowed);
    error ExceedsMaxWithdraw(uint256 requested, uint256 maxAllowed);
    error ExceedsMaxRedeem(uint256 requested, uint256 maxAllowed);
    error InsufficientAllowance(uint256 available, uint256 required);
    error InsufficientBalance(uint256 available, uint256 required);
    error InvalidFeeBps(uint256 feeBps);
    error StrategyCapExceeded(uint256 nextDeployed, uint256 maxDeployable);
    error InsufficientIdleLiquidity(uint256 requested, uint256 idleAvailable);
    error SafeTransferFailed();
    error MulDivOverflow();

    // -------------------------------------------------------------------------
    // Modifiers
    // -------------------------------------------------------------------------

    modifier nonReentrant() {
        if (_reentrancyStatus == 2) revert ReentrancyGuardReentrantCall();
        _reentrancyStatus = 2;
        _;
        _reentrancyStatus = 1;
    }

    modifier onlyOwner() {
        if (msg.sender != owner) revert Unauthorized();
        _;
    }

    modifier onlyStrategist() {
        if (msg.sender != strategist && msg.sender != owner) revert Unauthorized();
        _;
    }

    // -------------------------------------------------------------------------
    // Constructor
    // -------------------------------------------------------------------------

    /**
     * @param asset_ Underlying ERC-20 asset (e.g., Base Mainnet USDC 0x833589fCD6eDb6E08f4c7C32D4f71b54bdA02913).
     * @param name_ Vault share ERC-20 name.
     * @param symbol_ Vault share ERC-20 symbol.
     * @param feeRecipient_ Recipient of 20% HWM performance fee shares.
     * @param strategist_ Authorized strategy executor for Engine 1/2/4 capital allocation.
     */
    constructor(
        address asset_,
        string memory name_,
        string memory symbol_,
        address feeRecipient_,
        address strategist_
    ) {
        if (asset_ == address(0) || feeRecipient_ == address(0) || strategist_ == address(0)) {
            revert ZeroAddress();
        }
        _ASSET = IERC20(asset_);
        _ASSET_DECIMALS = _tryAssetDecimals(asset_);
        name = name_;
        symbol = symbol_;
        owner = msg.sender;
        feeRecipient = feeRecipient_;
        strategist = strategist_;
        performanceFeeBps = DEFAULT_PERFORMANCE_FEE_BPS;
        maxStrategyAllocationBps = 8_000;
        // Initial share price with virtual offset: 1 asset / 1e6 virtual shares = 1e21 RAY.
        highWaterMarkRay = RAY / VIRTUAL_SHARES;
        emit OwnershipTransferred(address(0), msg.sender);
    }

    // -------------------------------------------------------------------------
    // ERC-20 Metadata & Operations
    // -------------------------------------------------------------------------

    function decimals() public view returns (uint8) {
        return _ASSET_DECIMALS + DECIMALS_OFFSET;
    }

    function approve(address spender, uint256 amount) external returns (bool) {
        if (spender == address(0)) revert ZeroAddress();
        allowance[msg.sender][spender] = amount;
        emit Approval(msg.sender, spender, amount);
        return true;
    }

    function transfer(address to, uint256 amount) external returns (bool) {
        _transfer(msg.sender, to, amount);
        return true;
    }

    function transferFrom(address from, address to, uint256 amount) external returns (bool) {
        uint256 allowed = allowance[from][msg.sender];
        if (allowed != type(uint256).max) {
            if (allowed < amount) revert InsufficientAllowance(allowed, amount);
            unchecked {
                allowance[from][msg.sender] = allowed - amount;
            }
            emit Approval(from, msg.sender, allowance[from][msg.sender]);
        }
        _transfer(from, to, amount);
        return true;
    }

    // -------------------------------------------------------------------------
    // ERC-4626 Accounting & Preview Views
    // -------------------------------------------------------------------------

    function asset() external view returns (address) {
        return address(_ASSET);
    }

    /// @notice Idle USDC held directly in this vault contract.
    function idleAssets() public view returns (uint256) {
        return _ASSET.balanceOf(address(this));
    }

    /// @notice Total managed assets (idle USDC + active strategy principal).
    function totalAssets() public view returns (uint256) {
        return _ASSET.balanceOf(address(this)) + deployedStrategyAssets;
    }

    /// @notice Current pre-fee assets-per-share price scaled by 1e27 (RAY).
    function currentSharePriceRay() public view returns (uint256) {
        uint256 supply = totalSupply;
        if (supply == 0) {
            return highWaterMarkRay;
        }
        return _mulDivDown(totalAssets() + VIRTUAL_ASSETS, RAY, supply + VIRTUAL_SHARES);
    }

    /**
     * @notice Compute pending performance fee assets & shares accrued strictly above High-Water Mark.
     * @dev Management fee is 0%. Fee is charged exclusively on net new profit above highWaterMarkRay.
     */
    function previewPendingPerformanceFee()
        public
        view
        returns (uint256 grossProfitAssets, uint256 feeAssets, uint256 feeShares, uint256 postFeeHwmRay)
    {
        uint256 supply = totalSupply;
        if (supply == 0 || performanceFeeBps == 0) {
            return (0, 0, 0, highWaterMarkRay);
        }

        uint256 assetsNow = totalAssets();
        uint256 effAssets = assetsNow + VIRTUAL_ASSETS;
        uint256 effSupply = supply + VIRTUAL_SHARES;
        uint256 priceRay = _mulDivDown(effAssets, RAY, effSupply);

        if (priceRay <= highWaterMarkRay) {
            return (0, 0, 0, highWaterMarkRay);
        }

        uint256 profitPerShareRay = priceRay - highWaterMarkRay;
        // Profit attributable to external supply (rounded down so depositors are never overcharged).
        grossProfitAssets = _mulDivDown(profitPerShareRay, supply, RAY);
        feeAssets = _mulDivDown(grossProfitAssets, performanceFeeBps, BPS_DENOMINATOR);

        if (feeAssets == 0 || feeAssets >= assetsNow) {
            return (grossProfitAssets, 0, 0, highWaterMarkRay);
        }

        // Mint shares to feeRecipient such that feeShares / (effSupply + feeShares) = feeAssets / effAssets
        // => feeShares = floor(feeAssets * effSupply / (effAssets - feeAssets))
        feeShares = _mulDivDown(feeAssets, effSupply, effAssets - feeAssets);
        if (feeShares == 0) {
            return (grossProfitAssets, 0, 0, highWaterMarkRay);
        }

        postFeeHwmRay = _mulDivDown(effAssets, RAY, effSupply + feeShares);
        if (postFeeHwmRay < highWaterMarkRay) {
            postFeeHwmRay = highWaterMarkRay;
        }
    }

    function convertToShares(uint256 assets) public view returns (uint256) {
        return _convertToShares(assets, false);
    }

    function convertToAssets(uint256 shares) public view returns (uint256) {
        return _convertToAssets(shares, false);
    }

    function maxDeposit(address) public view returns (uint256) {
        return depositsPaused ? 0 : type(uint256).max;
    }

    function maxMint(address) public view returns (uint256) {
        return depositsPaused ? 0 : type(uint256).max;
    }

    function maxWithdraw(address owner_) public view returns (uint256) {
        uint256 ownerAssets = _previewRedeemPostFee(balanceOf[owner_]);
        uint256 idle = idleAssets();
        return ownerAssets < idle ? ownerAssets : idle;
    }

    function maxRedeem(address owner_) public view returns (uint256) {
        uint256 ownerShares = balanceOf[owner_];
        uint256 idle = idleAssets();
        uint256 maxSharesFromIdle = _previewDepositPostFee(idle);
        return ownerShares < maxSharesFromIdle ? ownerShares : maxSharesFromIdle;
    }

    function previewDeposit(uint256 assets) public view returns (uint256) {
        return _previewDepositPostFee(assets);
    }

    function previewMint(uint256 shares) public view returns (uint256) {
        (, , uint256 pendingFeeShares, ) = previewPendingPerformanceFee();
        return _mulDivUp(shares, totalAssets() + VIRTUAL_ASSETS, totalSupply + pendingFeeShares + VIRTUAL_SHARES);
    }

    function previewWithdraw(uint256 assets) public view returns (uint256) {
        (, , uint256 pendingFeeShares, ) = previewPendingPerformanceFee();
        return _mulDivUp(assets, totalSupply + pendingFeeShares + VIRTUAL_SHARES, totalAssets() + VIRTUAL_ASSETS);
    }

    function previewRedeem(uint256 shares) public view returns (uint256) {
        return _previewRedeemPostFee(shares);
    }

    // -------------------------------------------------------------------------
    // ERC-4626 Permissionless Deposit / Mint / Withdraw / Redeem
    // -------------------------------------------------------------------------

    /**
     * @notice Permissionlessly crystallize accrued HWM performance fee into vault shares.
     * @return feeShares Number of performance fee shares minted to `feeRecipient`.
     */
    function crystallizePerformanceFee() external nonReentrant returns (uint256 feeShares) {
        return _crystallizePerformanceFee();
    }

    function deposit(uint256 assets, address receiver) external nonReentrant returns (uint256 shares) {
        if (depositsPaused) revert DepositsPausedError();
        if (receiver == address(0)) revert ZeroAddress();
        if (assets == 0) revert ZeroAmount();

        _crystallizePerformanceFee();
        bool wasEmpty = (totalSupply == 0);

        uint256 maxAssets = maxDeposit(receiver);
        if (assets > maxAssets) revert ExceedsMaxDeposit(assets, maxAssets);

        shares = _convertToShares(assets, false);
        if (shares == 0) revert ZeroAmount();

        _safeTransferFrom(address(_ASSET), msg.sender, address(this), assets);
        _mint(receiver, shares);
        if (wasEmpty) {
            highWaterMarkRay = currentSharePriceRay();
        }

        emit Deposit(msg.sender, receiver, assets, shares);
    }

    function mint(uint256 shares, address receiver) external nonReentrant returns (uint256 assets) {
        if (depositsPaused) revert DepositsPausedError();
        if (receiver == address(0)) revert ZeroAddress();
        if (shares == 0) revert ZeroAmount();

        _crystallizePerformanceFee();
        bool wasEmpty = (totalSupply == 0);

        uint256 maxShares = maxMint(receiver);
        if (shares > maxShares) revert ExceedsMaxMint(shares, maxShares);

        assets = _convertToAssets(shares, true);
        if (assets == 0) revert ZeroAmount();

        _safeTransferFrom(address(_ASSET), msg.sender, address(this), assets);
        _mint(receiver, shares);
        if (wasEmpty) {
            highWaterMarkRay = currentSharePriceRay();
        }

        emit Deposit(msg.sender, receiver, assets, shares);
    }

    function withdraw(
        uint256 assets,
        address receiver,
        address owner_
    ) external nonReentrant returns (uint256 shares) {
        if (receiver == address(0) || owner_ == address(0)) revert ZeroAddress();
        if (assets == 0) revert ZeroAmount();

        _crystallizePerformanceFee();

        uint256 idle = idleAssets();
        if (assets > idle) revert InsufficientIdleLiquidity(assets, idle);

        uint256 maxAssets = _convertToAssets(balanceOf[owner_], false);
        if (assets > maxAssets) revert ExceedsMaxWithdraw(assets, maxAssets);

        shares = _convertToShares(assets, true);
        if (shares > balanceOf[owner_]) {
            shares = balanceOf[owner_];
        }

        if (msg.sender != owner_) {
            _spendAllowance(owner_, msg.sender, shares);
        }

        _burn(owner_, shares);
        _safeTransfer(address(_ASSET), receiver, assets);

        emit Withdraw(msg.sender, receiver, owner_, assets, shares);
    }

    function redeem(
        uint256 shares,
        address receiver,
        address owner_
    ) external nonReentrant returns (uint256 assets) {
        if (receiver == address(0) || owner_ == address(0)) revert ZeroAddress();
        if (shares == 0) revert ZeroAmount();

        _crystallizePerformanceFee();

        uint256 ownerBal = balanceOf[owner_];
        if (shares > ownerBal) revert ExceedsMaxRedeem(shares, ownerBal);

        assets = _convertToAssets(shares, false);
        if (assets == 0) revert ZeroAmount();

        uint256 idle = idleAssets();
        if (assets > idle) revert InsufficientIdleLiquidity(assets, idle);

        if (msg.sender != owner_) {
            _spendAllowance(owner_, msg.sender, shares);
        }

        _burn(owner_, shares);
        _safeTransfer(address(_ASSET), receiver, assets);

        emit Withdraw(msg.sender, receiver, owner_, assets, shares);
    }

    // -------------------------------------------------------------------------
    // Strategy Capital Routing (Engine 1 Governor -> Yield / Derivatives / Factoring)
    // -------------------------------------------------------------------------

    /**
     * @notice Deploy idle USDC to an approved strategy venue within maxStrategyAllocationBps cap.
     * @dev Updates deployedStrategyAssets 1:1 so totalAssets() remains invariant at deployment time.
     */
    function deployToStrategy(address target, uint256 assets) external nonReentrant onlyStrategist {
        if (target == address(0)) revert ZeroAddress();
        if (assets == 0) revert ZeroAmount();
        _crystallizePerformanceFee();

        uint256 idle = idleAssets();
        if (assets > idle) revert InsufficientIdleLiquidity(assets, idle);

        uint256 nextDeployed = deployedStrategyAssets + assets;
        uint256 maxDeployable = _mulDivDown(totalAssets(), maxStrategyAllocationBps, BPS_DENOMINATOR);
        if (nextDeployed > maxDeployable) {
            revert StrategyCapExceeded(nextDeployed, maxDeployable);
        }

        deployedStrategyAssets = nextDeployed;
        _safeTransfer(address(_ASSET), target, assets);
        emit StrategyDeployed(msg.sender, target, assets);
    }

    /**
     * @notice Return capital plus realized profit (or minus realized loss) from strategy venue.
     * @param principalRepaid Amount of previously deployed principal accounted as returned.
     * @param actualAssetsReturned Actual USDC transferred back into the vault by msg.sender.
     */
    function returnFromStrategy(
        uint256 principalRepaid,
        uint256 actualAssetsReturned
    ) external nonReentrant onlyStrategist {
        if (principalRepaid > deployedStrategyAssets) {
            principalRepaid = deployedStrategyAssets;
        }
        if (actualAssetsReturned > 0) {
            _safeTransferFrom(address(_ASSET), msg.sender, address(this), actualAssetsReturned);
        }
        deployedStrategyAssets -= principalRepaid;

        int256 pnl = int256(actualAssetsReturned) - int256(principalRepaid);
        emit StrategyReturned(msg.sender, principalRepaid, pnl);

        // Immediately crystallize 20% HWM fee on net new profit if share price exceeded HWM.
        _crystallizePerformanceFee();
    }

    // -------------------------------------------------------------------------
    // Governance Controls
    // -------------------------------------------------------------------------

    function setPerformanceFeeBps(uint256 newFeeBps) external onlyOwner {
        if (newFeeBps > MAX_PERFORMANCE_FEE_BPS) revert InvalidFeeBps(newFeeBps);
        _crystallizePerformanceFee();
        uint256 old = performanceFeeBps;
        performanceFeeBps = newFeeBps;
        emit PerformanceFeeUpdated(old, newFeeBps);
    }

    function setFeeRecipient(address newRecipient) external onlyOwner {
        if (newRecipient == address(0)) revert ZeroAddress();
        address old = feeRecipient;
        feeRecipient = newRecipient;
        emit FeeRecipientUpdated(old, newRecipient);
    }

    function setStrategist(address newStrategist) external onlyOwner {
        if (newStrategist == address(0)) revert ZeroAddress();
        address old = strategist;
        strategist = newStrategist;
        emit StrategistUpdated(old, newStrategist);
    }

    function setMaxStrategyAllocationBps(uint256 newCapBps) external onlyOwner {
        if (newCapBps > BPS_DENOMINATOR) revert InvalidFeeBps(newCapBps);
        maxStrategyAllocationBps = newCapBps;
    }

    function setDepositsPaused(bool paused) external onlyOwner {
        depositsPaused = paused;
        emit DepositsPausedUpdated(paused);
    }

    function transferOwnership(address newOwner) external onlyOwner {
        if (newOwner == address(0)) revert ZeroAddress();
        pendingOwner = newOwner;
        emit OwnershipTransferStarted(owner, newOwner);
    }

    function acceptOwnership() external {
        if (msg.sender != pendingOwner) revert Unauthorized();
        address old = owner;
        owner = pendingOwner;
        pendingOwner = address(0);
        emit OwnershipTransferred(old, owner);
    }

    // -------------------------------------------------------------------------
    // Internal Accounting, HWM Crystallization & Exact 512-bit Math
    // -------------------------------------------------------------------------

    function _crystallizePerformanceFee() internal returns (uint256 feeShares) {
        uint256 grossProfit;
        uint256 feeAssets;
        uint256 newHwmRay;
        (grossProfit, feeAssets, feeShares, newHwmRay) = previewPendingPerformanceFee();
        if (feeShares == 0) {
            return 0;
        }
        uint256 oldHwmRay = highWaterMarkRay;
        highWaterMarkRay = newHwmRay;
        totalPerformanceFeesAssets += feeAssets;
        _mint(feeRecipient, feeShares);
        emit PerformanceFeeCrystallized(feeRecipient, grossProfit, feeAssets, feeShares, oldHwmRay, newHwmRay);
    }

    function _previewDepositPostFee(uint256 assets) internal view returns (uint256) {
        (, , uint256 pendingFeeShares, ) = previewPendingPerformanceFee();
        return _mulDivDown(assets, totalSupply + pendingFeeShares + VIRTUAL_SHARES, totalAssets() + VIRTUAL_ASSETS);
    }

    function _previewRedeemPostFee(uint256 shares) internal view returns (uint256) {
        (, , uint256 pendingFeeShares, ) = previewPendingPerformanceFee();
        return _mulDivDown(shares, totalAssets() + VIRTUAL_ASSETS, totalSupply + pendingFeeShares + VIRTUAL_SHARES);
    }

    function _convertToShares(uint256 assets, bool roundUp) internal view returns (uint256) {
        uint256 supply = totalSupply + VIRTUAL_SHARES;
        uint256 assetsTot = totalAssets() + VIRTUAL_ASSETS;
        return roundUp ? _mulDivUp(assets, supply, assetsTot) : _mulDivDown(assets, supply, assetsTot);
    }

    function _convertToAssets(uint256 shares, bool roundUp) internal view returns (uint256) {
        uint256 supply = totalSupply + VIRTUAL_SHARES;
        uint256 assetsTot = totalAssets() + VIRTUAL_ASSETS;
        return roundUp ? _mulDivUp(shares, assetsTot, supply) : _mulDivDown(shares, assetsTot, supply);
    }

    function _mint(address to, uint256 amount) internal {
        totalSupply += amount;
        unchecked {
            balanceOf[to] += amount;
        }
        emit Transfer(address(0), to, amount);
    }

    function _burn(address from, uint256 amount) internal {
        uint256 bal = balanceOf[from];
        if (bal < amount) revert InsufficientBalance(bal, amount);
        unchecked {
            balanceOf[from] = bal - amount;
            totalSupply -= amount;
        }
        emit Transfer(from, address(0), amount);
    }

    function _transfer(address from, address to, uint256 amount) internal {
        if (to == address(0)) revert ZeroAddress();
        uint256 bal = balanceOf[from];
        if (bal < amount) revert InsufficientBalance(bal, amount);
        unchecked {
            balanceOf[from] = bal - amount;
            balanceOf[to] += amount;
        }
        emit Transfer(from, to, amount);
    }

    function _spendAllowance(address owner_, address spender, uint256 amount) internal {
        uint256 allowed = allowance[owner_][spender];
        if (allowed != type(uint256).max) {
            if (allowed < amount) revert InsufficientAllowance(allowed, amount);
            unchecked {
                allowance[owner_][spender] = allowed - amount;
            }
            emit Approval(owner_, spender, allowance[owner_][spender]);
        }
    }

    function _safeTransfer(address token, address to, uint256 value) internal {
        (bool ok, bytes memory ret) = token.call(abi.encodeWithSelector(IERC20.transfer.selector, to, value));
        if (!ok || (ret.length != 0 && !abi.decode(ret, (bool)))) {
            revert SafeTransferFailed();
        }
    }

    function _safeTransferFrom(address token, address from, address to, uint256 value) internal {
        (bool ok, bytes memory ret) = token.call(
            abi.encodeWithSelector(IERC20.transferFrom.selector, from, to, value)
        );
        if (!ok || (ret.length != 0 && !abi.decode(ret, (bool)))) {
            revert SafeTransferFailed();
        }
    }

    function _tryAssetDecimals(address token) private view returns (uint8) {
        (bool ok, bytes memory ret) = token.staticcall(abi.encodeWithSelector(IERC20.decimals.selector));
        if (ok && ret.length >= 32) {
            uint256 d = abi.decode(ret, (uint256));
            if (d <= 18) {
                return uint8(d);
            }
        }
        return 6;
    }

    /// @dev Full 512-bit precision floor(x * y / denominator).
    function _mulDivDown(uint256 x, uint256 y, uint256 denominator) internal pure returns (uint256 result) {
        unchecked {
            uint256 prod0;
            uint256 prod1;
            assembly {
                let mm := mulmod(x, y, not(0))
                prod0 := mul(x, y)
                prod1 := sub(sub(mm, prod0), lt(mm, prod0))
            }

            if (prod1 == 0) {
                if (denominator == 0) revert MulDivOverflow();
                assembly {
                    result := div(prod0, denominator)
                }
                return result;
            }

            if (denominator <= prod1) revert MulDivOverflow();

            uint256 remainder;
            assembly {
                remainder := mulmod(x, y, denominator)
                prod1 := sub(prod1, gt(remainder, prod0))
                prod0 := sub(prod0, remainder)
            }

            uint256 twos = denominator & (~denominator + 1);
            assembly {
                denominator := div(denominator, twos)
                prod0 := div(prod0, twos)
                twos := add(div(sub(0, twos), twos), 1)
            }

            prod0 |= prod1 * twos;

            uint256 inv = (3 * denominator) ^ 2;
            inv *= 2 - denominator * inv;
            inv *= 2 - denominator * inv;
            inv *= 2 - denominator * inv;
            inv *= 2 - denominator * inv;
            inv *= 2 - denominator * inv;
            inv *= 2 - denominator * inv;

            result = prod0 * inv;
        }
    }

    /// @dev Full 512-bit precision ceil(x * y / denominator).
    function _mulDivUp(uint256 x, uint256 y, uint256 denominator) internal pure returns (uint256 result) {
        result = _mulDivDown(x, y, denominator);
        unchecked {
            if (mulmod(x, y, denominator) > 0) {
                if (result == type(uint256).max) revert MulDivOverflow();
                result += 1;
            }
        }
    }
}
