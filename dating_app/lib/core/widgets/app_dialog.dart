import 'package:flutter/material.dart';
import '../../app/theme.dart';
import 'app_button.dart';

enum AppDialogType {
  warning,
  error,
  info,
  success,
}

class AppDialog extends StatelessWidget {
  final String title;
  final String message;
  final AppDialogType type;
  final String buttonText;
  final VoidCallback? onConfirm;

  const AppDialog({
    super.key,
    required this.title,
    required this.message,
    this.type = AppDialogType.warning,
    this.buttonText = 'Got It',
    this.onConfirm,
  });

  Color get _accentColor {
    switch (type) {
      case AppDialogType.warning:
        return AppTheme.primaryGold;
      case AppDialogType.error:
        return AppTheme.accentCoral;
      case AppDialogType.info:
        return const Color(0xFF3B82F6);
      case AppDialogType.success:
        return AppTheme.accentEmerald;
    }
  }

  IconData get _icon {
    switch (type) {
      case AppDialogType.warning:
        return Icons.warning_amber_rounded;
      case AppDialogType.error:
        return Icons.error_outline_rounded;
      case AppDialogType.info:
        return Icons.info_outline_rounded;
      case AppDialogType.success:
        return Icons.check_circle_outline_rounded;
    }
  }

  @override
  Widget build(BuildContext context) {
    return Dialog(
      backgroundColor: Colors.transparent,
      insetPadding: const EdgeInsets.symmetric(horizontal: 28, vertical: 24),
      child: Container(
        padding: const EdgeInsets.all(24),
        decoration: BoxDecoration(
          color: AppTheme.darkCard,
          borderRadius: BorderRadius.circular(24),
          border: Border.all(color: AppTheme.darkCardBorder),
          boxShadow: [
            BoxShadow(
              color: Colors.black.withOpacity(0.12),
              blurRadius: 30,
              offset: const Offset(0, 10),
            ),
          ],
        ),
        child: Column(
          mainAxisSize: MainAxisSize.min,
          children: [
            Container(
              width: 56,
              height: 56,
              decoration: BoxDecoration(
                color: _accentColor.withOpacity(0.12),
                shape: BoxShape.circle,
              ),
              child: Icon(
                _icon,
                color: _accentColor,
                size: 28,
              ),
            ),
            const SizedBox(height: 18),
            Text(
              title,
              style: const TextStyle(
                fontSize: 19,
                fontWeight: FontWeight.w700,
                color: AppTheme.textPrimary,
                letterSpacing: -0.2,
              ),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 10),
            Text(
              message,
              style: const TextStyle(
                fontSize: 14,
                color: AppTheme.textSecondary,
                height: 1.45,
              ),
              textAlign: TextAlign.center,
            ),
            const SizedBox(height: 24),
            AppButton(
              text: buttonText,
              color: _accentColor,
              textColor: Colors.white,
              height: 48,
              onPressed: () {
                Navigator.of(context, rootNavigator: true).pop();
                onConfirm?.call();
              },
            ),
          ],
        ),
      ),
    );
  }

  /// Show a generic AppDialog
  static Future<void> show(
    BuildContext context, {
    required String title,
    required String message,
    AppDialogType type = AppDialogType.warning,
    String buttonText = 'Got It',
    VoidCallback? onConfirm,
  }) {
    return showDialog<void>(
      context: context,
      barrierDismissible: true,
      builder: (ctx) => AppDialog(
        title: title,
        message: message,
        type: type,
        buttonText: buttonText,
        onConfirm: onConfirm,
      ),
    );
  }

  /// Show a warning dialog (golden accent)
  static Future<void> showWarning(
    BuildContext context, {
    String title = 'Notice',
    required String message,
    String buttonText = 'Got It',
    VoidCallback? onConfirm,
  }) {
    return show(
      context,
      title: title,
      message: message,
      type: AppDialogType.warning,
      buttonText: buttonText,
      onConfirm: onConfirm,
    );
  }

  /// Show an error dialog (coral accent)
  static Future<void> showError(
    BuildContext context, {
    String title = 'Attention',
    required String message,
    String buttonText = 'OK',
    VoidCallback? onConfirm,
  }) {
    return show(
      context,
      title: title,
      message: message,
      type: AppDialogType.error,
      buttonText: buttonText,
      onConfirm: onConfirm,
    );
  }

  /// Show an information dialog (blue accent)
  static Future<void> showInfo(
    BuildContext context, {
    String title = 'Information',
    required String message,
    String buttonText = 'Understood',
    VoidCallback? onConfirm,
  }) {
    return show(
      context,
      title: title,
      message: message,
      type: AppDialogType.info,
      buttonText: buttonText,
      onConfirm: onConfirm,
    );
  }

  /// Show a success dialog (emerald accent)
  static Future<void> showSuccess(
    BuildContext context, {
    String title = 'Success',
    required String message,
    String buttonText = 'Continue',
    VoidCallback? onConfirm,
  }) {
    return show(
      context,
      title: title,
      message: message,
      type: AppDialogType.success,
      buttonText: buttonText,
      onConfirm: onConfirm,
    );
  }
}
