import 'dart:io';

import 'package:flutter/material.dart';
import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:vix_indicator/screens/vix_home_page.dart';
import 'package:vix_indicator/services/vix_history_service.dart';
import 'package:vix_indicator/services/vix_service.dart';

const String _fixtureDirectory = '../vix-backend/tests/fixtures/api';

String _fixture(String fileName) =>
    File('$_fixtureDirectory/$fileName').readAsStringSync();

/// Builds the home page against a fake backend.
///
/// [latestResponse] answers `/vix/latest`; history always returns the 1W
/// fixture.
Future<void> _pumpHomePage(
  WidgetTester tester, {
  required http.Response Function() latestResponse,
}) async {
  final client = MockClient((request) async {
    if (request.url.path.endsWith('/vix/latest')) {
      return latestResponse();
    }
    return http.Response(_fixture('history_1w.json'), 200);
  });
  await tester.pumpWidget(
    MaterialApp(
      home: VixHomePage(
        title: 'Vix Indicator',
        vixService: VixService(client: client, baseUrl: 'http://backend.test'),
        vixHistoryService:
            VixHistoryService(client: client, baseUrl: 'http://backend.test'),
      ),
    ),
  );
  await tester.pump();
  await tester.pump();
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  testWidgets('shows the value without a banner when data is current',
      (tester) async {
    await _pumpHomePage(
      tester,
      latestResponse: () =>
          http.Response(_fixture('latest_current.json'), 200),
    );

    expect(find.text('17.42'), findsOneWidget);
    expect(find.textContaining('out of date'), findsNothing);
    expect(find.textContaining('delayed'), findsNothing);

    // Unmounting the page cancels its 60 second poll timer.
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('shows a delayed banner', (tester) async {
    await _pumpHomePage(
      tester,
      latestResponse: () =>
          http.Response(_fixture('latest_delayed.json'), 200),
    );

    expect(find.textContaining('Data is delayed'), findsOneWidget);

    // Unmounting the page cancels its 60 second poll timer.
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('shows a stale banner', (tester) async {
    await _pumpHomePage(
      tester,
      latestResponse: () => http.Response(_fixture('latest_stale.json'), 200),
    );

    expect(find.textContaining('Data is out of date'), findsOneWidget);
    expect(find.text('17.42'), findsOneWidget);

    // Unmounting the page cancels its 60 second poll timer.
    await tester.pumpWidget(const SizedBox());
  });

  testWidgets('shows an error with retry, and recovers on retry',
      (tester) async {
    var shouldFail = true;
    await _pumpHomePage(
      tester,
      latestResponse: () => shouldFail
          ? http.Response(_fixture('error_internal_error.json'), 500)
          : http.Response(_fixture('latest_current.json'), 200),
    );

    expect(find.text('Could not load VIX data'), findsOneWidget);
    expect(find.text('17.42'), findsNothing);

    shouldFail = false;
    await tester.tap(find.widgetWithText(OutlinedButton, 'Retry').first);
    await tester.pump();
    await tester.pump();

    expect(find.text('Could not load VIX data'), findsNothing);
    expect(find.text('17.42'), findsOneWidget);

    // Unmounting the page cancels its 60 second poll timer.
    await tester.pumpWidget(const SizedBox());
  });
}
