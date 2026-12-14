// ignore_for_file: prefer_initializing_formals
import 'dart:async';
import 'dart:convert';
import 'dart:io';

import 'package:http/http.dart' as http;
import 'package:shared_preferences/shared_preferences.dart';

import '../config/app_config.dart';
import '../models/vix_history_point.dart';
import 'history_range_storage_service.dart';
import 'vix_service_exception.dart';

/// Reads VIX candles from our backend.
///
/// The last good response for each range is kept in SharedPreferences and
/// served when the backend cannot be reached.
class VixHistoryService {
  static const Duration defaultRequestTimeout = Duration(seconds: 10);
  static const String _cacheKeyPrefix = 'vix_history_cache_';

  final http.Client _client;
  final String _baseUrl;
  final Duration _requestTimeout;

  VixHistoryService({
    http.Client? client,
    String baseUrl = AppConfig.apiBaseUrl,
    Duration requestTimeout = defaultRequestTimeout,
  })  : _client = client ?? http.Client(),
        _baseUrl = baseUrl,
        _requestTimeout = requestTimeout;

  /// Fetches the candles for [range], oldest first.
  ///
  /// If the request fails and a cached response for [range] exists, the cached
  /// candles are returned. Otherwise a [VixServiceException] is thrown.
  Future<List<VixHistoryPoint>> fetchHistory(ChartRange range) async {
    final preferences = await SharedPreferences.getInstance();
    final cacheKey = '$_cacheKeyPrefix${range.apiValue}';

    try {
      final responseBody = await _requestHistory(range);
      final points = _parsePoints(responseBody);
      await preferences.setString(cacheKey, responseBody);
      return points;
    } on VixServiceException {
      final cachedBody = preferences.getString(cacheKey);
      if (cachedBody != null) {
        try {
          return _parsePoints(cachedBody);
        } on Object {
          await preferences.remove(cacheKey);
        }
      }
      rethrow;
    }
  }

  Future<String> _requestHistory(ChartRange range) async {
    final http.Response response;
    try {
      response = await _client
          .get(AppConfig.apiUri(
            'vix/history',
            queryParameters: {'range': range.apiValue},
            baseUrl: _baseUrl,
          ))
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
      return response.body;
    }
    if (statusCode == 404 || statusCode == 503) {
      throw VixServiceException(
        VixServiceFailure.noData,
        'No VIX history is available yet.',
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
      'Failed to load VIX history ($statusCode).',
      statusCode: statusCode,
    );
  }

  List<VixHistoryPoint> _parsePoints(String responseBody) {
    try {
      final jsonData = json.decode(responseBody) as Map<String, dynamic>;
      return (jsonData['data'] as List<dynamic>)
          .map((candle) =>
              VixHistoryPoint.fromApiJson(candle as Map<String, dynamic>))
          .toList();
    } on Object {
      throw const VixServiceException(
        VixServiceFailure.server,
        'The VIX server sent an unreadable response.',
      );
    }
  }
}
