import 'package:flutter/material.dart';

import 'app_colors.dart';

class AppTheme {
  static ThemeData get dark {
    final colorScheme = ColorScheme.fromSeed(
      seedColor: AppColors.coral,
      brightness: Brightness.dark,
    ).copyWith(
      primary: AppColors.coral,
      onPrimary: AppColors.navy,
      secondary: AppColors.offWhite,
      surface: AppColors.navy,
      onSurface: AppColors.offWhite,
      surfaceContainer: AppColors.navyLight,
      surfaceContainerHigh: AppColors.navyLight,
    );

    return ThemeData(
      useMaterial3: true,
      colorScheme: colorScheme,
      scaffoldBackgroundColor: AppColors.navy,
      appBarTheme: const AppBarTheme(
        backgroundColor: AppColors.coral,
        foregroundColor: AppColors.navy,
        surfaceTintColor: Colors.transparent,
      ),
      navigationBarTheme: NavigationBarThemeData(
        backgroundColor: AppColors.navy,
        indicatorColor: AppColors.coral.withValues(alpha: 0.25),
      ),
      outlinedButtonTheme: OutlinedButtonThemeData(
        style: OutlinedButton.styleFrom(
          foregroundColor: AppColors.offWhite,
          side: BorderSide(color: AppColors.offWhite.withValues(alpha: 0.3)),
        ),
      ),
    );
  }
}
