import 'dart:async';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:shared_preferences/shared_preferences.dart';
import 'package:vix_indicator/services/history_range_storage_service.dart';
import 'package:vix_indicator/services/vix_history_service.dart';
import 'package:vix_indicator/services/vix_service_exception.dart';

const String _fixtureDirectory = '../vix-backend/tests/fixtures/api';

String _fixture(String fileName) =>
    File('$_fixtureDirectory/$fileName').readAsStringSync();

VixHistoryService _serviceWith(
  Future<http.Response> Function(http.Request request) handler, {
  Duration requestTimeout = VixHistoryService.defaultRequestTimeout,
}) {
  return VixHistoryService(
    client: MockClient(handler),
    baseUrl: 'http://backend.test',
    requestTimeout: requestTimeout,
  );
}

void main() {
  setUp(() => SharedPreferences.setMockInitialValues({}));

  group('VixHistoryService.fetchHistory', () {
    const fixtureByRange = {
      ChartRange.day: 'history_1d.json',
      ChartRange.week: 'history_1w.json',
      ChartRange.month: 'history_1m.json',
      ChartRange.year: 'history_1y.json',
      ChartRange.fiveYear: 'history_5y.json',
    };

    for (final entry in fixtureByRange.entries) {
      test('requests and parses ${entry.key.label}', () async {
        late http.Request sentRequest;
        final service = _serviceWith((request) async {
          sentRequest = request;
          return http.Response(_fixture(entry.value), 200);
        });

        final points = await service.fetchHistory(entry.key);

        expect(sentRequest.url.path, '/api/v1/vix/history');
        expect(sentRequest.url.queryParameters['range'], entry.key.apiValue);
        expect(points, isNotEmpty);
      });
    }

    test('returns no points for an empty range', () async {
      final service = _serviceWith(
        (request) async => http.Response(_fixture('history_empty.json'), 200),
      );

      expect(await service.fetchHistory(ChartRange.day), isEmpty);
    });

    test('falls back to the cached response when the request fails', () async {
      await _serviceWith(
        (request) async => http.Response(_fixture('history_1w.json'), 200),
      ).fetchHistory(ChartRange.week);

      final offlineService = _serviceWith(
        (request) async => throw const SocketException('offline'),
      );
      final points = await offlineService.fetchHistory(ChartRange.week);

      expect(points, isNotEmpty);
    });

    test('keeps a separate cache for each range', () async {
      await _serviceWith(
        (request) async => http.Response(_fixture('history_1w.json'), 200),
      ).fetchHistory(ChartRange.week);

      final offlineService = _serviceWith(
        (request) async => http.Response('oops', 500),
      );

      expect(
        () => offlineService.fetchHistory(ChartRange.month),
        throwsA(isA<VixServiceException>()),
      );
    });

    test('does not cache an unreadable response', () async {
      final service = _serviceWith(
        (request) async => http.Response('not json', 200),
      );

      await expectLater(
        service.fetchHistory(ChartRange.week),
        throwsA(isA<VixServiceException>()),
      );
      final preferences = await SharedPreferences.getInstance();
      expect(preferences.getKeys(), isEmpty);
    });

    test('maps a 500 to a server failure when nothing is cached', () async {
      final service = _serviceWith(
        (request) async => http.Response('oops', 500),
      );

      await expectLater(
        service.fetchHistory(ChartRange.week),
        throwsA(isA<VixServiceException>()
            .having((e) => e.failure, 'failure', VixServiceFailure.server)),
      );
    });

    test('maps a slow response to a timeout failure', () async {
      final service = _serviceWith(
        (request) => Completer<http.Response>().future,
        requestTimeout: const Duration(milliseconds: 50),
      );

      await expectLater(
        service.fetchHistory(ChartRange.week),
        throwsA(isA<VixServiceException>()
            .having((e) => e.failure, 'failure', VixServiceFailure.timeout)),
      );
    });
  });
}
