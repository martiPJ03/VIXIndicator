// ignore_for_file: prefer_initializing_formals
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;

import '../config/app_config.dart';
import '../models/vix_data.dart';
import 'vix_service_exception.dart';

/// Reads the latest VIX value from our backend.
///
/// The returned [VixData] carries `status` and `isStale`, so callers can tell
/// a fresh value from an old one the backend is still serving.
class VixService {
  static const Duration defaultRequestTimeout = Duration(seconds: 10);

  final http.Client _client;
  final String _baseUrl;
  final Duration _requestTimeout;

  VixService({
    http.Client? client,
    String baseUrl = AppConfig.apiBaseUrl,
    Duration requestTimeout = defaultRequestTimeout,
  })  : _client = client ?? http.Client(),
        _baseUrl = baseUrl,
        _requestTimeout = requestTimeout;

  Future<VixData> fetchVixData() async {
    final http.Response response;
    try {
      response = await _client
          .get(AppConfig.apiUri('vix/latest', baseUrl: _baseUrl))
          .timeout(_requestTimeout);
    } on TimeoutException {
      throw const VixServiceException(
        VixServiceFailure.timeout,
        'The VIX server took too long to respond.',
      );
    } on SocketException {
      throw const VixServiceException(
        VixServiceFailure.network,
        'Could not reach the VIX server.',
      );
    } on http.ClientException {
      throw const VixServiceException(
        VixServiceFailure.network,
        'Could not reach the VIX server.',
      );
    }

    final statusCode = response.statusCode;
    if (statusCode == 200) {
      try {
        final jsonData = json.decode(response.body) as Map<String, dynamic>;
        return VixData.fromApiJson(jsonData);
      } on Object {
        throw VixServiceException(
          VixServiceFailure.server,
          'The VIX server sent an unreadable response.',
          statusCode: statusCode,
        );
      }
    }
    if (statusCode == 404 || statusCode == 503) {
      throw VixServiceException(
        VixServiceFailure.noData,
        'No VIX data is available yet.',
        statusCode: statusCode,
      );
    }
    if (statusCode == 429) {
      throw VixServiceException(
        VixServiceFailure.rateLimited,
        'Too many requests. Try again shortly.',
        statusCode: statusCode,
      );
    }
    throw VixServiceException(
      VixServiceFailure.server,
      'Failed to load VIX data ($statusCode).',
      statusCode: statusCode,
    );
  }
}
