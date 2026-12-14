import 'package:flutter/material.dart';
import 'package:flutter/services.dart';
import 'services/notifications_service.dart';
import 'main_page.dart';
import 'theme/theme.dart';
import 'package:workmanager/workmanager.dart';
import 'services/background_service.dart';

void main() async {
	WidgetsFlutterBinding.ensureInitialized();

  await _hideNavigationBar();

  // Hide the bar again whenever it is revealed (swipe, dialog, app resume).
  SystemChrome.setSystemUIChangeCallback((isSystemUiVisible) async {
    if (isSystemUiVisible) {
      await Future<void>.delayed(const Duration(seconds: 2));
      await _hideNavigationBar();
    }
  });

  Workmanager().initialize(
    vixBackgroundTaskDispatcher,
  );

  Workmanager().registerPeriodicTask(
    "1",
    vixBackgroundTaskName,
    frequency: const Duration(minutes: 15),
  );

	await NotificationsService.initialize();
	await NotificationsService.requestPermission();
	
  	runApp(const MyApp());
}

/// Hides the Android navigation bar at the bottom; keeps the status bar.
Future<void> _hideNavigationBar() {
  return SystemChrome.setEnabledSystemUIMode(
    SystemUiMode.manual,
    overlays: [SystemUiOverlay.top],
  );
}

class MyApp extends StatelessWidget {
  const MyApp({super.key});

  @override
  Widget build(BuildContext context) {
    return MaterialApp(
      title: 'Vix Indicator',
      theme: AppTheme.dark,
      home: const MainPage(),
    );
  }
}