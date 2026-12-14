import 'dart:async';
import 'dart:io';

import 'package:flutter_test/flutter_test.dart';
import 'package:http/http.dart' as http;
import 'package:http/testing.dart';
import 'package:vix_indicator/models/data_status.dart';
import 'package:vix_indicator/services/vix_service.dart';
import 'package:vix_indicator/services/vix_service_exception.dart';

const String _fixtureDirectory = '../vix-backend/tests/fixtures/api';

String _fixture(String fileName) =>
    File('$_fixtureDirectory/$fileName').readAsStringSync();

VixService _serviceReturning(String body, int statusCode) {
  return VixService(
    client: MockClient((request) async {
      expect(request.url.path, '/api/v1/vix/latest');
      return http.Response(body, statusCode);
    }),
    baseUrl: 'http://backend.test',
  );
}

Future<VixServiceException> _failureOf(VixService service) async {
  try {
    await service.fetchVixData();
  } on VixServiceException catch (exception) {
    return exception;
  }
  fail('Expected a VixServiceException');
}

void main() {
  group('VixService.fetchVixData', () {
    test('returns a current value', () async {
      final vixData = await _serviceReturning(
        _fixture('latest_current.json'),
        200,
      ).fetchVixData();

      expect(vixData.status, DataStatus.current);
      expect(vixData.isStale, isFalse);
    });

    test('exposes staleness', () async {
      final vixData = await _serviceReturning(
        _fixture('latest_stale.json'),
        200,
      ).fetchVixData();

      expect(vixData.status, DataStatus.stale);
      expect(vixData.isStale, isTrue);
    });

    test('maps a 500 to a server failure', () async {
      final exception = await _failureOf(_serviceReturning('oops', 500));

      expect(exception.failure, VixServiceFailure.server);
      expect(exception.statusCode, 500);
    });

    test('maps an empty database to a no-data failure', () async {
      final exception = await _failureOf(
        _serviceReturning(_fixture('error_data_unavailable.json'), 503),
      );

      expect(exception.failure, VixServiceFailure.noData);
    });

    test('maps 429 to a rate-limited failure', () async {
      final exception = await _failureOf(
        _serviceReturning(_fixture('error_rate_limited.json'), 429),
      );

      expect(exception.failure, VixServiceFailure.rateLimited);
    });

    test('maps a malformed 200 body to a server failure', () async {
      final exception = await _failureOf(_serviceReturning('not json', 200));

      expect(exception.failure, VixServiceFailure.server);
    });

    test('maps a connection error to a network failure', () async {
      final service = VixService(
        client: MockClient((request) async => throw const SocketException('x')),
        baseUrl: 'http://backend.test',
      );

      expect((await _failureOf(service)).failure, VixServiceFailure.network);
    });

    test('maps a slow response to a timeout failure', () async {
      final service = VixService(
        client: MockClient((request) => Completer<http.Response>().future),
        baseUrl: 'http://backend.test',
        requestTimeout: const Duration(milliseconds: 50),
      );

      expect((await _failureOf(service)).failure, VixServiceFailure.timeout);
    });
  });
}
