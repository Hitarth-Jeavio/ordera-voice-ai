import 'dart:convert';

import 'package:http/http.dart' as http;

class ApiService {
  ApiService({required this.baseUrl});

  final String baseUrl;

  Future<AuthResult> authenticate(String accessToken) async {
    final uri = Uri.parse('$baseUrl/auth');
    final response = await http.post(
      uri,
      headers: {'Content-Type': 'application/json'},
      body: jsonEncode({'access_token': accessToken}),
    );
    if (response.statusCode != 200) {
      final body = jsonDecode(response.body);
      throw Exception(body['detail'] ?? 'Auth failed');
    }
    final data = jsonDecode(response.body) as Map<String, dynamic>;
    return AuthResult(
      accessToken: data['access_token'] as String,
      userId: data['user_id'] as String,
    );
  }
}

class AuthResult {
  AuthResult({required this.accessToken, required this.userId});
  final String accessToken;
  final String userId;
}
