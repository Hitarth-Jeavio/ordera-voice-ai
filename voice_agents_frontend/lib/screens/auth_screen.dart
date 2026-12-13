import 'package:flutter/material.dart';

import '../services/api_service.dart';
import '../services/storage_service.dart';

class AuthScreen extends StatefulWidget {
  const AuthScreen({super.key, required this.baseUrl});

  final String baseUrl;

  @override
  State<AuthScreen> createState() => _AuthScreenState();
}

class _AuthScreenState extends State<AuthScreen> {
  final _tokenController = TextEditingController();
  final _serverUrlController = TextEditingController();
  bool _loading = false;
  String? _error;

  @override
  void initState() {
    super.initState();
    _serverUrlController.text = widget.baseUrl;
    StorageService.getBaseUrl().then((url) {
      if (mounted) _serverUrlController.text = url;
    });
  }

  Future<void> _submit() async {
    final token = _tokenController.text.trim();
    final baseUrl = _serverUrlController.text.trim();
    if (token.isEmpty) {
      setState(() {
        _error = 'Enter an access token';
      });
      return;
    }
    if (baseUrl.isEmpty) {
      setState(() {
        _error = 'Enter server URL';
      });
      return;
    }
    setState(() {
      _loading = true;
      _error = null;
    });
    try {
      await StorageService.saveBaseUrl(baseUrl);
      final api = ApiService(baseUrl: baseUrl);
      final result = await api.authenticate(token);
      await StorageService.saveAccessToken(result.accessToken);
      if (!mounted) return;
      Navigator.of(context).pushReplacementNamed('/voice');
    } catch (e) {
      if (!mounted) return;
      String msg = e.toString().replaceFirst('Exception: ', '');
      if (msg.toLowerCase().contains('connection refused') ||
          msg.toLowerCase().contains('socket')) {
        msg = 'Cannot reach server. Check that the backend is running and the Server URL is correct (e.g. http://10.0.2.2:8080 on Android emulator).';
      }
      setState(() {
        _error = msg;
        _loading = false;
      });
    }
  }

  @override
  void dispose() {
    _tokenController.dispose();
    _serverUrlController.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      body: SafeArea(
        child: Padding(
          padding: const EdgeInsets.all(24),
          child: Column(
            mainAxisAlignment: MainAxisAlignment.center,
            crossAxisAlignment: CrossAxisAlignment.stretch,
            children: [
              Text(
                'Ordera',
                style: Theme.of(context).textTheme.headlineMedium,
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 8),
              Text(
                'Sign in with your access token',
                style: Theme.of(context).textTheme.bodyMedium?.copyWith(
                      color: Theme.of(context).colorScheme.onSurfaceVariant,
                    ),
                textAlign: TextAlign.center,
              ),
              const SizedBox(height: 32),
              TextField(
                controller: _serverUrlController,
                decoration: const InputDecoration(
                  labelText: 'Server URL',
                  border: OutlineInputBorder(),
                  hintText: 'https://your-server-url',
                ),
                keyboardType: TextInputType.url,
                textInputAction: TextInputAction.next,
              ),
              const SizedBox(height: 16),
              TextField(
                controller: _tokenController,
                decoration: const InputDecoration(
                  labelText: 'Access token',
                  border: OutlineInputBorder(),
                  hintText: 'Paste your token',
                ),
                obscureText: true,
                textInputAction: TextInputAction.done,
                onSubmitted: (_) => _submit(),
              ),
              if (_error != null) ...[
                const SizedBox(height: 12),
                Text(
                  _error!,
                  style: TextStyle(color: Theme.of(context).colorScheme.error),
                ),
              ],
              const SizedBox(height: 24),
              FilledButton(
                onPressed: _loading ? null : _submit,
                child: _loading
                    ? const SizedBox(
                        height: 24,
                        width: 24,
                        child: CircularProgressIndicator(strokeWidth: 2),
                      )
                    : const Text('Continue'),
              ),
            ],
          ),
        ),
      ),
    );
  }
}
