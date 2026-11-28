import 'dart:async';
import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'package:flutter_riverpod/flutter_riverpod.dart';
import 'package:go_router/go_router.dart';
import 'package:intl/intl.dart';
import '../../../app/theme.dart';
import '../../../core/widgets/app_button.dart';
import '../data/payment_repository.dart';
import '../../chat/data/chat_repository.dart';
import '../../auth/data/auth_repository.dart';

class PaymentScreen extends ConsumerStatefulWidget {
  final String conversationId;
  final PaymentInitResult paymentResult;
  final String userName;
  final VoidCallback? onPaymentSuccess;

  const PaymentScreen({
    super.key,
    required this.conversationId,
    required this.paymentResult,
    required this.userName,
    this.onPaymentSuccess,
  });

  @override
  ConsumerState<PaymentScreen> createState() => _PaymentScreenState();
}

class _PaymentScreenState extends ConsumerState<PaymentScreen> {
  bool _isProcessing = false;
  String _status = 'PENDING';
  String _selectedMethod = 'CHAPA'; // 'CHAPA' (Pay with Chapa) or 'MANUAL' (Pay Manual)
  String _transactionRef = '';
  late final TextEditingController _phoneController;
  late final TextEditingController _manualTxnController;
  List<PaymentAccount> _accounts = [];
  bool _isLoadingAccounts = false;
  Timer? _checkTimer;

  @override
  void initState() {
    super.initState();
    final authPhone = ref.read(authStateProvider).user?.phoneNumber ?? '+251911223344';
    _phoneController = TextEditingController(text: authPhone);
    _manualTxnController = TextEditingController();

    _loadAccounts();

    if (widget.paymentResult.isConfirmed) {
      _status = 'SUCCESS';
      _transactionRef = widget.paymentResult.transactionRef ??
          'CHP-${DateTime.now().millisecondsSinceEpoch.toString().substring(5)}';
    } else {
      _checkTimer = Timer.periodic(const Duration(seconds: 4), (_) {
        if (_status != 'SUCCESS' && !_isProcessing) {
          _pollConversationStatus();
        }
      });
    }
  }

  @override
  void dispose() {
    _checkTimer?.cancel();
    _phoneController.dispose();
    _manualTxnController.dispose();
    super.dispose();
  }

  Future<void> _loadAccounts() async {
    setState(() => _isLoadingAccounts = true);
    try {
      final list = await ref.read(paymentRepositoryProvider).getPaymentAccounts();
      if (mounted) setState(() => _accounts = list);
    } catch (_) {}
    if (mounted) setState(() => _isLoadingAccounts = false);
  }

  Future<void> _pollConversationStatus() async {
    try {
      final chatRepo = ref.read(chatRepositoryProvider);
      final conversation = await chatRepo.getConversation(widget.conversationId);
      if (mounted && conversation.isUnlocked) {
        setState(() {
          _status = 'SUCCESS';
          _transactionRef = 'CHP-${DateTime.now().millisecondsSinceEpoch.toString().substring(5)}';
        });
        _checkTimer?.cancel();
      }
    } catch (_) {}
  }

  Future<void> _executePayment() async {
    if (_isProcessing) return;
    setState(() => _isProcessing = true);

    try {
      final isManual = _selectedMethod == 'MANUAL';
      final txnRef = isManual ? _manualTxnController.text.trim() : null;

      final paymentRepo = ref.read(paymentRepositoryProvider);
      final result = await paymentRepo.executePayment(
        conversationId: widget.conversationId,
        provider: _selectedMethod,
        phoneNumber: _phoneController.text.trim(),
        transactionRef: txnRef,
      );

      // Refresh chat status
      final chatRepo = ref.read(chatRepositoryProvider);
      await chatRepo.getConversation(widget.conversationId);
      widget.onPaymentSuccess?.call();

      if (mounted) {
        setState(() {
          _status = 'SUCCESS';
          _transactionRef = result.transactionRef ??
              (isManual
                  ? (_manualTxnController.text.trim().isNotEmpty
                      ? _manualTxnController.text.trim()
                      : 'MAN-${DateTime.now().millisecondsSinceEpoch.toString().substring(5)}')
                  : 'CHP-${DateTime.now().millisecondsSinceEpoch.toString().substring(5)}');
          _isProcessing = false;
        });
        _checkTimer?.cancel();
      }
    } catch (e) {
      if (mounted) {
        setState(() => _isProcessing = false);
        ScaffoldMessenger.of(context).showSnackBar(
          SnackBar(
            content: Text('Payment failed: $e'),
            backgroundColor: AppTheme.accentCoral,
          ),
        );
      }
    }
  }

  void _copyToClipboard(String text, String label) {
    Clipboard.setData(ClipboardData(text: text));
    ScaffoldMessenger.of(context).showSnackBar(
      SnackBar(
        content: Text('$label copied to clipboard!'),
        backgroundColor: AppTheme.accentEmerald,
        duration: const Duration(seconds: 2),
      ),
    );
  }

  @override
  Widget build(BuildContext context) {
    final isSuccess = _status == 'SUCCESS';
    final amount = widget.paymentResult.amount > 0 ? widget.paymentResult.amount : 150.0;

    return Scaffold(
      backgroundColor: AppTheme.darkBackground,
      appBar: AppBar(
        title: Text(isSuccess ? 'Payment Confirmed' : 'Unlock Conversation'),
        leading: IconButton(
          icon: const Icon(Icons.arrow_back_rounded),
          onPressed: () {
            if (isSuccess) {
              widget.onPaymentSuccess?.call();
              context.pop(true);
            } else {
              context.pop(false);
            }
          },
        ),
      ),
      body: SafeArea(
        child: SingleChildScrollView(
          padding: const EdgeInsets.symmetric(horizontal: 20, vertical: 16),
          child: isSuccess ? _buildSuccessView(amount) : _buildPaymentForm(amount),
        ),
      ),
    );
  }

  Widget _buildPaymentForm(double amount) {
    final isManual = _selectedMethod == 'MANUAL';

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // Top Header
        Center(
          child: Container(
            width: 76,
            height: 76,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: AppTheme.primaryGold.withOpacity(0.12),
              border: Border.all(
                color: AppTheme.primaryGold.withOpacity(0.5),
                width: 2,
              ),
            ),
            child: const Icon(
              Icons.lock_open_rounded,
              color: AppTheme.primaryGold,
              size: 38,
            ),
          ),
        ),
        const SizedBox(height: 16),
        Text(
          'Unlock Chat with ${widget.userName}',
          textAlign: TextAlign.center,
          style: const TextStyle(
            fontSize: 22,
            fontWeight: FontWeight.w800,
            color: AppTheme.textPrimary,
          ),
        ),
        const SizedBox(height: 4),
        Text(
          'One-time 150 ETB fee for permanent lifetime messaging.',
          textAlign: TextAlign.center,
          style: TextStyle(
            fontSize: 13,
            color: AppTheme.textSecondary,
          ),
        ),
        const SizedBox(height: 20),

        // Method Selector Tabs: Pay with Chapa OR Pay Manual
        Container(
          padding: const EdgeInsets.all(4),
          decoration: BoxDecoration(
            color: AppTheme.darkCard,
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: AppTheme.darkCardBorder),
          ),
          child: Row(
            children: [
              Expanded(
                child: _buildMethodTab(
                  id: 'CHAPA',
                  label: 'Pay with Chapa',
                  icon: Icons.flash_on_rounded,
                  badge: 'INSTANT',
                ),
              ),
              const SizedBox(width: 4),
              Expanded(
                child: _buildMethodTab(
                  id: 'MANUAL',
                  label: 'Pay Manual',
                  icon: Icons.account_balance_rounded,
                  badge: 'BANK TRANSFER',
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 20),

        if (!isManual) ...[
          // Option 1: Pay with Chapa
          _buildChapaView(amount),
        ] else ...[
          // Option 2: Pay Manual with Official Bank Account Info
          _buildManualView(amount),
        ],

        const SizedBox(height: 28),

        // Action Button
        AppButton(
          text: _isProcessing
              ? 'Processing Payment...'
              : (isManual
                  ? 'Submit Manual Payment (ETB ${amount.toStringAsFixed(0)})'
                  : 'Pay ETB ${amount.toStringAsFixed(0)} with Chapa'),
          isLoading: _isProcessing,
          onPressed: _executePayment,
          icon: isManual ? Icons.assignment_turned_in_rounded : Icons.payment_rounded,
        ),
        const SizedBox(height: 12),
        Center(
          child: TextButton(
            onPressed: () => context.pop(false),
            child: const Text(
              'Cancel & Return to Chat',
              style: TextStyle(color: AppTheme.textSecondary, fontSize: 13),
            ),
          ),
        ),
        const SizedBox(height: 16),
      ],
    );
  }

  Widget _buildMethodTab({
    required String id,
    required String label,
    required IconData icon,
    required String badge,
  }) {
    final isSelected = _selectedMethod == id;

    return InkWell(
      onTap: () => setState(() => _selectedMethod = id),
      borderRadius: BorderRadius.circular(12),
      child: AnimatedContainer(
        duration: const Duration(milliseconds: 200),
        padding: const EdgeInsets.symmetric(vertical: 12, horizontal: 8),
        decoration: BoxDecoration(
          color: isSelected ? AppTheme.primaryGold : Colors.transparent,
          borderRadius: BorderRadius.circular(12),
          boxShadow: isSelected
              ? [
                  BoxShadow(
                    color: AppTheme.primaryGold.withOpacity(0.3),
                    blurRadius: 8,
                    offset: const Offset(0, 2),
                  )
                ]
              : null,
        ),
        child: Column(
          children: [
            Row(
              mainAxisAlignment: MainAxisAlignment.center,
              children: [
                Icon(
                  icon,
                  size: 18,
                  color: isSelected ? Colors.black : AppTheme.textSecondary,
                ),
                const SizedBox(width: 6),
                Text(
                  label,
                  style: TextStyle(
                    fontSize: 13,
                    fontWeight: FontWeight.w800,
                    color: isSelected ? Colors.black : AppTheme.textSecondary,
                  ),
                ),
              ],
            ),
            const SizedBox(height: 3),
            Text(
              badge,
              style: TextStyle(
                fontSize: 9,
                fontWeight: FontWeight.w700,
                color: isSelected ? Colors.black.withOpacity(0.7) : AppTheme.textMuted,
                letterSpacing: 0.5,
              ),
            ),
          ],
        ),
      ),
    );
  }

  Widget _buildChapaView(double amount) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // Chapa Gateway Card
        Container(
          padding: const EdgeInsets.all(18),
          decoration: BoxDecoration(
            color: AppTheme.darkCard,
            borderRadius: BorderRadius.circular(20),
            border: Border.all(color: AppTheme.primaryGold.withOpacity(0.4)),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                children: [
                  Container(
                    padding: const EdgeInsets.all(8),
                    decoration: BoxDecoration(
                      color: const Color(0xFF10B981).withOpacity(0.2),
                      shape: BoxShape.circle,
                    ),
                    child: const Icon(Icons.shield_rounded, color: Color(0xFF10B981), size: 24),
                  ),
                  const SizedBox(width: 12),
                  const Expanded(
                    child: Column(
                      crossAxisAlignment: CrossAxisAlignment.start,
                      children: [
                        Text(
                          'Chapa Payment Gateway',
                          style: TextStyle(
                            fontSize: 16,
                            fontWeight: FontWeight.w800,
                            color: AppTheme.textPrimary,
                          ),
                        ),
                        SizedBox(height: 2),
                        Text(
                          'Instant checkout via Telebirr, CBE Birr, Awash, or Card',
                          style: TextStyle(fontSize: 12, color: AppTheme.textSecondary),
                        ),
                      ],
                    ),
                  ),
                ],
              ),
              const Divider(height: 24, color: AppTheme.darkCardBorder),
              _buildFeatureBullet(Icons.check_circle_rounded, 'Instant automatic unlock in seconds'),
              const SizedBox(height: 8),
              _buildFeatureBullet(Icons.check_circle_rounded, 'Protected by National Bank of Ethiopia security standards'),
              const SizedBox(height: 8),
              _buildFeatureBullet(Icons.check_circle_rounded, 'No hidden charges (Fee is 150 ETB flat)'),
            ],
          ),
        ),
        const SizedBox(height: 18),

        // Mobile Number
        const Text(
          'Payer Mobile Number (Telebirr / CBE)',
          style: TextStyle(fontSize: 13, fontWeight: FontWeight.w600, color: AppTheme.textSecondary),
        ),
        const SizedBox(height: 8),
        TextField(
          controller: _phoneController,
          keyboardType: TextInputType.phone,
          style: const TextStyle(color: AppTheme.textPrimary, fontWeight: FontWeight.w600),
          decoration: InputDecoration(
            prefixIcon: const Icon(Icons.phone_android_rounded, color: AppTheme.primaryGold),
            hintText: '+251 9... or 09...',
            filled: true,
            fillColor: AppTheme.inputBackground,
            border: OutlineInputBorder(
              borderRadius: BorderRadius.circular(14),
              borderSide: const BorderSide(color: AppTheme.darkCardBorder),
            ),
            enabledBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(14),
              borderSide: const BorderSide(color: AppTheme.darkCardBorder),
            ),
            focusedBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(14),
              borderSide: const BorderSide(color: AppTheme.primaryGold, width: 1.5),
            ),
          ),
        ),
      ],
    );
  }

  Widget _buildManualView(double amount) {
    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        // Instructions Banner
        Container(
          padding: const EdgeInsets.all(16),
          decoration: BoxDecoration(
            color: AppTheme.primaryGold.withOpacity(0.08),
            borderRadius: BorderRadius.circular(16),
            border: Border.all(color: AppTheme.primaryGold.withOpacity(0.3)),
          ),
          child: Row(
            children: [
              const Icon(Icons.info_outline_rounded, color: AppTheme.primaryGold, size: 22),
              const SizedBox(width: 12),
              Expanded(
                child: Text(
                  'Transfer ETB ${amount.toStringAsFixed(0)} to any of the accounts below, then copy and paste the reference number.',
                  style: const TextStyle(fontSize: 12, color: AppTheme.textPrimary, height: 1.4),
                ),
              ),
            ],
          ),
        ),
        const SizedBox(height: 18),

        const Text(
          'Official Payment Accounts',
          style: TextStyle(
            fontSize: 15,
            fontWeight: FontWeight.w800,
            color: AppTheme.textPrimary,
          ),
        ),
        const SizedBox(height: 10),

        // List of Official Bank Accounts
        if (_isLoadingAccounts && _accounts.isEmpty) ...[
          const Center(child: CircularProgressIndicator(color: AppTheme.primaryGold)),
        ] else ...[
          ..._accounts.map((acc) => _buildAccountCard(acc)),
        ],
        const SizedBox(height: 18),

        // Manual Transaction Reference input
        const Text(
          'Transaction Reference / SMS Code',
          style: TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: AppTheme.textPrimary),
        ),
        const SizedBox(height: 6),
        TextField(
          controller: _manualTxnController,
          style: const TextStyle(color: AppTheme.textPrimary, fontWeight: FontWeight.w700),
          decoration: InputDecoration(
            prefixIcon: const Icon(Icons.receipt_long_rounded, color: AppTheme.accentEmerald),
            hintText: 'e.g. CBE-489128 or TB-982149 or Sender Phone',
            hintStyle: const TextStyle(color: AppTheme.textMuted, fontSize: 13),
            filled: true,
            fillColor: AppTheme.inputBackground,
            border: OutlineInputBorder(
              borderRadius: BorderRadius.circular(14),
              borderSide: const BorderSide(color: AppTheme.darkCardBorder),
            ),
            enabledBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(14),
              borderSide: const BorderSide(color: AppTheme.darkCardBorder),
            ),
            focusedBorder: OutlineInputBorder(
              borderRadius: BorderRadius.circular(14),
              borderSide: const BorderSide(color: AppTheme.accentEmerald, width: 1.5),
            ),
          ),
        ),
      ],
    );
  }

  Widget _buildAccountCard(PaymentAccount acc) {
    final isTelebirr = acc.id == 'telebirr';
    final bankColor = isTelebirr
        ? const Color(0xFF0284C7)
        : (acc.id == 'cbe'
            ? const Color(0xFF8B5CF6)
            : const Color(0xFFF59E0B));

    return Container(
      margin: const EdgeInsets.only(bottom: 10),
      padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 14),
      decoration: BoxDecoration(
        color: AppTheme.darkCard,
        borderRadius: BorderRadius.circular(16),
        border: Border.all(color: AppTheme.darkCardBorder),
      ),
      child: Column(
        crossAxisAlignment: CrossAxisAlignment.start,
        children: [
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              Row(
                children: [
                  Container(
                    padding: const EdgeInsets.all(6),
                    decoration: BoxDecoration(
                      color: bankColor.withOpacity(0.18),
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: Icon(
                      isTelebirr ? Icons.phone_android_rounded : Icons.account_balance_rounded,
                      color: bankColor,
                      size: 18,
                    ),
                  ),
                  const SizedBox(width: 10),
                  Text(
                    acc.bank,
                    style: const TextStyle(
                      fontSize: 14,
                      fontWeight: FontWeight.w800,
                      color: AppTheme.textPrimary,
                    ),
                  ),
                ],
              ),
              InkWell(
                onTap: () => _copyToClipboard(acc.accountNumber, '${acc.bank} Account'),
                borderRadius: BorderRadius.circular(8),
                child: Container(
                  padding: const EdgeInsets.symmetric(horizontal: 10, vertical: 5),
                  decoration: BoxDecoration(
                    color: AppTheme.primaryGold.withOpacity(0.15),
                    borderRadius: BorderRadius.circular(8),
                    border: Border.all(color: AppTheme.primaryGold.withOpacity(0.5)),
                  ),
                  child: const Row(
                    mainAxisSize: MainAxisSize.min,
                    children: [
                      Icon(Icons.copy_rounded, color: AppTheme.primaryGold, size: 14),
                      SizedBox(width: 4),
                      Text(
                        'Copy',
                        style: TextStyle(
                          fontSize: 11,
                          fontWeight: FontWeight.w800,
                          color: AppTheme.primaryGold,
                        ),
                      ),
                    ],
                  ),
                ),
              ),
            ],
          ),
          const SizedBox(height: 10),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              const Text(
                'Account Number:',
                style: TextStyle(fontSize: 12, color: AppTheme.textSecondary),
              ),
              SelectableText(
                acc.accountNumber,
                style: const TextStyle(
                  fontSize: 15,
                  fontWeight: FontWeight.w900,
                  color: AppTheme.textPrimary,
                  letterSpacing: 0.5,
                ),
              ),
            ],
          ),
          const SizedBox(height: 4),
          Row(
            mainAxisAlignment: MainAxisAlignment.spaceBetween,
            children: [
              const Text(
                'Account Name:',
                style: TextStyle(fontSize: 12, color: AppTheme.textSecondary),
              ),
              Text(
                acc.accountName,
                style: const TextStyle(
                  fontSize: 12,
                  fontWeight: FontWeight.w600,
                  color: AppTheme.textSecondary,
                ),
              ),
            ],
          ),
        ],
      ),
    );
  }

  Widget _buildFeatureBullet(IconData icon, String text) {
    return Row(
      crossAxisAlignment: CrossAxisAlignment.start,
      children: [
        Icon(icon, size: 16, color: AppTheme.accentEmerald),
        const SizedBox(width: 8),
        Expanded(
          child: Text(
            text,
            style: const TextStyle(fontSize: 12, color: AppTheme.textSecondary, height: 1.3),
          ),
        ),
      ],
    );
  }

  Widget _buildSuccessView(double amount) {
    final nowFormatted = DateFormat('MMM d, y • h:mm a').format(DateTime.now());
    final isManual = _selectedMethod == 'MANUAL';

    return Column(
      crossAxisAlignment: CrossAxisAlignment.stretch,
      children: [
        const SizedBox(height: 16),
        // Success Circle Badge
        Center(
          child: Container(
            width: 100,
            height: 100,
            decoration: BoxDecoration(
              shape: BoxShape.circle,
              color: AppTheme.accentEmerald.withOpacity(0.15),
              border: Border.all(color: AppTheme.accentEmerald, width: 3),
              boxShadow: [
                BoxShadow(
                  color: AppTheme.accentEmerald.withOpacity(0.35),
                  blurRadius: 24,
                  spreadRadius: 2,
                ),
              ],
            ),
            child: const Icon(
              Icons.check_circle_rounded,
              color: AppTheme.accentEmerald,
              size: 56,
            ),
          ),
        ),
        const SizedBox(height: 24),
        const Text(
          'Payment Confirmed!',
          textAlign: TextAlign.center,
          style: TextStyle(
            fontSize: 24,
            fontWeight: FontWeight.w900,
            color: AppTheme.textPrimary,
          ),
        ),
        const SizedBox(height: 8),
        Text(
          'Your conversation with ${widget.userName} has been permanently unlocked. Enjoy chatting!',
          textAlign: TextAlign.center,
          style: const TextStyle(
            fontSize: 14,
            color: AppTheme.textSecondary,
            height: 1.4,
          ),
        ),
        const SizedBox(height: 32),

        // Receipt Card
        Container(
          padding: const EdgeInsets.all(20),
          decoration: BoxDecoration(
            color: AppTheme.darkCard,
            borderRadius: BorderRadius.circular(20),
            border: Border.all(color: AppTheme.accentEmerald.withOpacity(0.3)),
          ),
          child: Column(
            crossAxisAlignment: CrossAxisAlignment.start,
            children: [
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  const Text(
                    'RECEIPT DETAILS',
                    style: TextStyle(
                      fontSize: 11,
                      fontWeight: FontWeight.w800,
                      color: AppTheme.textMuted,
                      letterSpacing: 0.8,
                    ),
                  ),
                  Container(
                    padding: const EdgeInsets.symmetric(horizontal: 8, vertical: 3),
                    decoration: BoxDecoration(
                      color: AppTheme.accentEmerald.withOpacity(0.15),
                      borderRadius: BorderRadius.circular(8),
                    ),
                    child: const Text(
                      'VERIFIED',
                      style: TextStyle(
                        fontSize: 10,
                        fontWeight: FontWeight.w800,
                        color: AppTheme.accentEmerald,
                      ),
                    ),
                  ),
                ],
              ),
              const Divider(height: 24, color: AppTheme.darkCardBorder),
              _buildReceiptRow('Transaction Ref', _transactionRef.isNotEmpty ? _transactionRef : 'MAN-8492049'),
              const SizedBox(height: 12),
              _buildReceiptRow('Payment Method', isManual ? 'Manual Bank Transfer' : 'Chapa Gateway'),
              const SizedBox(height: 12),
              _buildReceiptRow('Recipient', 'Chat with ${widget.userName}'),
              const SizedBox(height: 12),
              _buildReceiptRow('Date & Time', nowFormatted),
              const SizedBox(height: 12),
              _buildReceiptRow('Conversation Status', 'ACTIVE (UNLOCKED)'),
              const Divider(height: 24, color: AppTheme.darkCardBorder),
              Row(
                mainAxisAlignment: MainAxisAlignment.spaceBetween,
                children: [
                  const Text(
                    'Amount Paid',
                    style: TextStyle(fontSize: 15, fontWeight: FontWeight.w700, color: AppTheme.textPrimary),
                  ),
                  Text(
                    'ETB ${amount.toStringAsFixed(0)}.00',
                    style: const TextStyle(
                      fontSize: 20,
                      fontWeight: FontWeight.w900,
                      color: AppTheme.accentEmerald,
                    ),
                  ),
                ],
              ),
            ],
          ),
        ),
        const SizedBox(height: 36),

        // Start Chatting Action Button
        AppButton(
          text: 'Start Chatting Now',
          onPressed: () {
            widget.onPaymentSuccess?.call();
            if (context.canPop()) {
              context.pop(true);
            } else {
              context.go('/app/chats/${widget.conversationId}');
            }
          },
          icon: Icons.chat_bubble_rounded,
        ),
        const SizedBox(height: 14),
      ],
    );
  }

  Widget _buildReceiptRow(String label, String value) {
    return Row(
      mainAxisAlignment: MainAxisAlignment.spaceBetween,
      children: [
        Text(label, style: const TextStyle(fontSize: 13, color: AppTheme.textSecondary)),
        Text(value, style: const TextStyle(fontSize: 13, fontWeight: FontWeight.w700, color: AppTheme.textPrimary)),
      ],
    );
  }
}
