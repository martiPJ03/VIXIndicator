import 'dart:convert';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:vix_indicator/config/app_config.dart';
import 'package:vix_indicator/models/data_status.dart';
import 'package:vix_indicator/models/vix_data.dart';
import 'package:vix_indicator/models/vix_history_point.dart';

/// The backend's saved responses, shared so the two sides cannot drift apart.
/// `flutter test` runs from the package root.
const String _fixtureDirectory = '../vix-backend/tests/fixtures/api';

Map<String, dynamic> _loadFixture(String fileName) {
  final fileContents = File('$_fixtureDirectory/$fileName').readAsStringSync();
  return jsonDecode(fileContents) as Map<String, dynamic>;
}

List<VixHistoryPoint> _parseHistory(String fileName) {
  final response = _loadFixture(fileName);
  return (response['data'] as List)
      .map((point) =>
          VixHistoryPoint.fromApiJson(point as Map<String, dynamic>))
      .toList();
}

void main() {
  group('VixData.fromApiJson', () {
    test('parses a current value', () {
      final vixData = VixData.fromApiJson(_loadFixture('latest_current.json'));

      expect(vixData.currentValue, 17.42);
      expect(vixData.valueChange, -0.38);
      expect(vixData.valueChangePercent, -2.13);
      expect(vixData.previousClose, 17.8);
      expect(vixData.status, DataStatus.current);
      expect(vixData.isStale, isFalse);
      expect(
        vixData.lastTradeTime.toUtc(),
        DateTime.utc(2026, 12, 10, 15, 30),
      );
      expect(
        vixData.lastUpdated!.toUtc(),
        DateTime.utc(2026, 12, 10, 15, 32, 5),
      );
    });

    test('converts instants to local time', () {
      final vixData = VixData.fromApiJson(_loadFixture('latest_current.json'));

      expect(vixData.lastTradeTime.isUtc, isFalse);
      expect(vixData.lastUpdated!.isUtc, isFalse);
    });

    test('parses a delayed value', () {
      final vixData = VixData.fromApiJson(_loadFixture('latest_delayed.json'));

      expect(vixData.status, DataStatus.delayed);
      expect(vixData.isStale, isFalse);
    });

    test('parses a stale value', () {
      final vixData = VixData.fromApiJson(_loadFixture('latest_stale.json'));

      expect(vixData.status, DataStatus.stale);
      expect(vixData.isStale, isTrue);
    });

    test('keeps change fields null when there is no previous close', () {
      final vixData = VixData.fromApiJson(
        _loadFixture('latest_no_previous_close.json'),
      );

      expect(vixData.currentValue, 17.42);
      expect(vixData.valueChange, isNull);
      expect(vixData.valueChangePercent, isNull);
      expect(vixData.previousClose, isNull);
    });

    test('accepts whole numbers sent without a decimal point', () {
      final json = _loadFixture('latest_current.json')
        ..['value'] = 17
        ..['change'] = -1;

      final vixData = VixData.fromApiJson(json);

      expect(vixData.currentValue, 17.0);
      expect(vixData.valueChange, -1.0);
    });

    test('treats the reserved unavailable status as stale data', () {
      final json = _loadFixture('latest_stale.json')
        ..['status'] = 'unavailable';

      final vixData = VixData.fromApiJson(json);

      expect(vixData.status, DataStatus.unavailable);
      expect(vixData.isStale, isTrue);
    });

    test('maps an unknown status to stale', () {
      expect(DataStatus.fromApiValue('something_new'), DataStatus.stale);
    });
  });

  group('VixHistoryPoint.fromApiJson', () {
    test('parses intraday candles and converts them to local time', () {
      final points = _parseHistory('history_1d.json');

      expect(points, hasLength(5));
      expect(points.first.date.isUtc, isFalse);
      expect(points.first.date.toUtc(), DateTime.utc(2026, 12, 10, 15, 10));
      expect(points.first.open, 17.62);
      expect(points.first.high, 17.66);
      expect(points.first.low, 17.55);
      expect(points.first.close, 17.58);
      expect(points.last.close, 17.42);
    });

    test('keeps the calendar date of daily candles', () {
      final points = _parseHistory('history_1m.json');

      expect(points.first.date, DateTime(2026, 11, 10));
      expect(points.last.date, DateTime(2026, 12, 10));
      expect(points.first.date.isUtc, isFalse);
    });

    test('parses every history fixture', () {
      for (final fileName in [
        'history_1d.json',
        'history_1w.json',
        'history_1m.json',
        'history_1y.json',
        'history_5y.json',
      ]) {
        final points = _parseHistory(fileName);
        expect(points, isNotEmpty, reason: fileName);
        for (final point in points) {
          expect(point.low <= point.high, isTrue, reason: fileName);
        }
      }
    });

    test('parses an empty history', () {
      expect(_parseHistory('history_empty.json'), isEmpty);
    });

    test('rejects a candle with both timestamp and date', () {
      expect(
        () => VixHistoryPoint.fromApiJson({
          'timestamp': '2026-12-10T15:30:00Z',
          'date': '2026-12-10',
          'open': 1.0,
          'high': 1.0,
          'low': 1.0,
          'close': 1.0,
        }),
        throwsFormatException,
      );
    });

    test('rejects a candle with neither timestamp nor date', () {
      expect(
        () => VixHistoryPoint.fromApiJson({
          'open': 1.0,
          'high': 1.0,
          'low': 1.0,
          'close': 1.0,
        }),
        throwsFormatException,
      );
    });
  });

  group('AppConfig.apiUri', () {
    test('joins base URL, version path and endpoint', () {
      final uri = AppConfig.apiUri(
        'vix/latest',
        baseUrl: 'http://192.168.1.50:8000',
      );

      expect(uri.toString(), 'http://192.168.1.50:8000/api/v1/vix/latest');
    });

    test('ignores a trailing slash on the base URL', () {
      final uri = AppConfig.apiUri('health', baseUrl: 'http://host:8000/');

      expect(uri.toString(), 'http://host:8000/api/v1/health');
    });

    test('adds query parameters', () {
      final uri = AppConfig.apiUri(
        'vix/history',
        queryParameters: {'range': '1d'},
        baseUrl: 'http://host:8000',
      );

      expect(uri.toString(), 'http://host:8000/api/v1/vix/history?range=1d');
    });
  });
}
