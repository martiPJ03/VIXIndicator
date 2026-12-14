/// Build-time configuration, set with `--dart-define`.
///
/// Example:
/// `flutter run --dart-define=API_BASE_URL=http://192.168.1.50:8000`
class AppConfig {
  AppConfig._();

  /// Host of the VIX backend, without a path.
  ///
  /// The default is the address the Android emulator uses to reach the
  /// development machine. A real phone needs `API_BASE_URL` set explicitly.
  static const String apiBaseUrl = String.fromEnvironment(
    'API_BASE_URL',
    defaultValue: 'http://10.0.2.2:8000',
  );

  static const String apiVersionPath = '/api/v1';

  /// Builds the URL of a backend endpoint, such as `vix/latest`.
  static Uri apiUri(
    String endpointPath, {
    Map<String, String>? queryParameters,
    String baseUrl = apiBaseUrl,
  }) {
    final trimmedBaseUrl = baseUrl.endsWith('/')
        ? baseUrl.substring(0, baseUrl.length - 1)
        : baseUrl;
    return Uri.parse('$trimmedBaseUrl$apiVersionPath/$endpointPath')
        .replace(queryParameters: queryParameters);
  }
}
