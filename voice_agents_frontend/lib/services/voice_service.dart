import 'dart:async';
import 'dart:convert';
import 'dart:typed_data';

import 'package:web_socket_channel/web_socket_channel.dart';

/// Discriminated union of messages arriving from the backend WebSocket.
sealed class VoiceEvent {}

class VoiceEventJson extends VoiceEvent {
  VoiceEventJson(this.data);
  final Map<String, dynamic> data;
}

class VoiceEventAudio extends VoiceEvent {
  VoiceEventAudio(this.bytes);
  final Uint8List bytes;
}

/// WebSocket client that bridges the Flutter app to the backend /ws endpoint.
class VoiceService {
  VoiceService({
    required this.baseUrl,
    required this.accessToken,
  });

  final String baseUrl;
  final String accessToken;

  WebSocketChannel? _channel;
  StreamSubscription? _sub;
  final _eventController = StreamController<VoiceEvent>.broadcast();

  Stream<VoiceEvent> get events => _eventController.stream;

  bool get isConnected =>
      _channel != null && _channel!.closeCode == null && _channel!.closeReason == null;

  void connect() {
    final wsUrl = baseUrl
        .replaceFirst('http://', 'ws://')
        .replaceFirst('https://', 'wss://');
    final uri = Uri.parse('$wsUrl/ws').replace(
      queryParameters: {'token': accessToken},
    );
    _channel = WebSocketChannel.connect(uri);
    _sub = _channel!.stream.listen(
      _onMessage,
      onError: _eventController.addError,
      onDone: () {
        _eventController.add(VoiceEventJson({'type': 'connection_closed'}));
      },
      cancelOnError: false,
    );
  }

  void _onMessage(dynamic message) {
    if (message is Uint8List || message is List<int>) {
      _eventController.add(VoiceEventAudio(
        message is Uint8List ? message : Uint8List.fromList(message),
      ));
      return;
    }
    if (message is String) {
      try {
        final data = jsonDecode(message) as Map<String, dynamic>;
        _eventController.add(VoiceEventJson(data));
      } catch (_) {}
    }
  }

  void sendText(String text) {
    if (_channel == null) return;
    _channel!.sink.add(jsonEncode({'type': 'InjectUserMessage', 'content': text}));
  }

  void sendAudio(Uint8List bytes) {
    if (_channel == null) return;
    _channel!.sink.add(bytes);
  }

  void disconnect() {
    _sub?.cancel();
    _channel?.sink.close();
    _channel = null;
    _sub = null;
  }

  void dispose() {
    disconnect();
    _eventController.close();
  }
}
