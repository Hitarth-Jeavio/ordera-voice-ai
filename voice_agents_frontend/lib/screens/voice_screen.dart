import 'dart:async';

import 'package:flutter/foundation.dart';
import 'package:flutter/material.dart';
import 'package:record/record.dart';

import '../services/audio_helper.dart';
import '../services/storage_service.dart';
import '../services/voice_service.dart';
import '../services/screen_recording_service.dart';

class VoiceScreen extends StatefulWidget {
  const VoiceScreen({super.key, required this.baseUrl});

  final String baseUrl;

  @override
  State<VoiceScreen> createState() => _VoiceScreenState();
}

class _VoiceScreenState extends State<VoiceScreen> {
  final _textController = TextEditingController();
  final _messages = <_Message>[];
  VoiceService? _voice;
  StreamSubscription<VoiceEvent>? _eventSub;
  StreamSubscription<Uint8List>? _micStreamSub;
  final AudioPlaybackHelper _audioPlayback = AudioPlaybackHelper(sampleRate: 24000);
  final AudioRecorder _recorder = AudioRecorder();
  final ScreenRecordingService _screenRecorder = ScreenRecordingService();
  bool _connected = false;
  bool _muted = false;
  // True while the agent is sending TTS audio (between first audio byte and AgentAudioDone).
  bool _agentAudioActive = false;
  bool _reconnecting = false;
  String? _error;
  int _micChunksSent = 0;
  Timer? _recordingTimer;

  @override
  void initState() {
    super.initState();
    _loadTokenAndConnect();
  }

  Future<void> _loadTokenAndConnect() async {
    final token = await StorageService.getAccessToken();
    if (token == null || token.isEmpty) {
      if (!mounted) return;
      Navigator.of(context).pushReplacementNamed('/');
      return;
    }
    final baseUrl = await StorageService.getBaseUrl();
    _voice = VoiceService(baseUrl: baseUrl, accessToken: token);
    _voice!.connect();
    _eventSub = _voice!.events.listen(_onVoiceEvent);
    setState(() => _connected = true);
    _startMicStream();
  }

  Future<void> _startMicStream() async {
    if (_voice == null) return;
    final hasPermission = await _recorder.hasPermission();
    if (!hasPermission) {
      if (mounted) setState(() => _error = 'Microphone permission required');
      return;
    }
    try {
      final stream = await _recorder.startStream(
        const RecordConfig(
          encoder: AudioEncoder.pcm16bits,
          sampleRate: 16000,
          numChannels: 1,
          echoCancel: true,   // Android AEC: cancels speaker audio leaking into mic
          noiseSuppress: true,
        ),
      );
      _micChunksSent = 0;
      _micStreamSub = stream.listen(
        (Uint8List chunk) {
          if (_muted || _voice == null || chunk.isEmpty) return;

          if (_agentAudioActive) {
            // During agent speech, only forward audio above a peak threshold.
            // Below it is likely speaker echo — skip to avoid self-triggering.
            final bd = ByteData.sublistView(chunk);
            int peak = 0;
            for (var i = 0; i < chunk.length - 1; i += 32) {
              final v = bd.getInt16(i, Endian.little).abs();
              if (v > peak) peak = v;
            }
            if (peak < 3000) return;
            // Peak loud enough — user is speaking over the agent (barge-in).
            debugPrint('[Voice] Barge-in triggered (peak=$peak)');
            _agentAudioActive = false;
            _audioPlayback.clear();
          }

          _voice!.sendAudio(chunk);
          _micChunksSent++;
          if (_micChunksSent % 100 == 0) {
            debugPrint('[Voice] Mic audio sent: $_micChunksSent chunks');
          }
        },
        onError: (e) {
          debugPrint('[Voice] Mic stream error: $e');
          if (mounted) setState(() => _error = e.toString());
        },
        onDone: () => debugPrint('[Voice] Mic stream ended'),
      );
      if (mounted) setState(() => _error = null);
    } catch (e) {
      if (mounted) setState(() => _error = e.toString());
    }
  }

  Future<void> _stopMicStream() async {
    _micStreamSub?.cancel();
    _micStreamSub = null;
    await _recorder.stop();
  }

  Future<void> _reconnect() async {
    if (_reconnecting || !mounted) return;
    _reconnecting = true;

    _eventSub?.cancel();
    _voice?.dispose();
    _voice = null;
    await _stopMicStream();
    _agentAudioActive = false;
    await _audioPlayback.clear();

    if (mounted) setState(() => _connected = false);
    debugPrint('[Voice] Reconnecting in 1 s…');
    await Future.delayed(const Duration(seconds: 1));
    if (!mounted) { _reconnecting = false; return; }

    final token = await StorageService.getAccessToken();
    if (token == null || token.isEmpty) { _reconnecting = false; return; }
    final baseUrl = await StorageService.getBaseUrl();

    _voice = VoiceService(baseUrl: baseUrl, accessToken: token);
    _voice!.connect();
    _eventSub = _voice!.events.listen(_onVoiceEvent);
    if (mounted) setState(() { _connected = true; _error = null; });
    await _startMicStream();

    _reconnecting = false;
    debugPrint('[Voice] Reconnected');
  }

  void _onVoiceEvent(VoiceEvent event) {
    if (!mounted) return;
    switch (event) {
      case VoiceEventJson(:final data):
        final type = data['type'] as String?;
        debugPrint('[Voice] Event: $type');
        if (type == 'ConversationText') {
          setState(() {
            _messages.add(_Message(
              role: data['role'] as String? ?? 'assistant',
              content: data['content'] as String? ?? '',
            ));
          });
        } else if (type == 'UserStartedSpeaking') {
          if (_agentAudioActive) {
            // Deepgram VAD detected user speech during agent TTS — barge-in.
            debugPrint('[Voice] UserStartedSpeaking – barge-in, clearing playback');
            _agentAudioActive = false;
            _audioPlayback.clear();
          }
        } else if (type == 'AgentAudioDone') {
          // Keep _agentAudioActive true until flush completes — otherwise
          // speaker echo during the flush gets forwarded to Deepgram and
          // the bot triggers itself.
          _audioPlayback.flush().then((_) {
            _agentAudioActive = false;
            debugPrint('[Voice] Flush done, mic unmuted');
          });
        } else if (type == 'connection_closed') {
          _reconnect();
        } else if (type == 'error') {
          final msg = data['message'] as String? ?? 'Unknown error';
          debugPrint('[Voice] Error from server: $msg');
          setState(() => _error = msg);
          _reconnect();
        }
        break;
      case VoiceEventAudio(:final bytes):
        _agentAudioActive = true;
        _audioPlayback.addBytes(bytes);
        break;
    }
  }

  void _sendText() {
    final text = _textController.text.trim();
    if (text.isEmpty || _voice == null) return;
    if (_agentAudioActive) {
      _agentAudioActive = false;
      _audioPlayback.clear();
    }
    _voice!.sendText(text);
    setState(() {
      _messages.add(_Message(role: 'user', content: text));
      _textController.clear();
    });
  }

  String _formatRecordingDuration() {
    final duration = _screenRecorder.recordingDuration;
    if (duration == null) return '0:00';
    final minutes = duration.inMinutes;
    final seconds = duration.inSeconds % 60;
    return '$minutes:${seconds.toString().padLeft(2, '0')}';
  }

  Future<void> _toggleScreenRecording() async {
    if (_screenRecorder.isRecording) {
      final path = await _screenRecorder.stopRecording();
      _recordingTimer?.cancel();
      _recordingTimer = null;
      if (mounted) {
        setState(() {});
        if (path != null) {
          ScaffoldMessenger.of(context).showSnackBar(
            SnackBar(
              content: Text('Recording saved: ${path.split('/').last}'),
              duration: const Duration(seconds: 3),
              action: SnackBarAction(
                label: 'View',
                onPressed: _showRecordingsList,
              ),
            ),
          );
        }
      }
    } else {
      final success = await _screenRecorder.startRecording();
      if (success) {
        _recordingTimer = Timer.periodic(const Duration(seconds: 1), (_) {
          if (mounted) setState(() {});
        });
        if (mounted) {
          setState(() {});
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(
              content: Text('Screen recording started'),
              duration: Duration(seconds: 2),
            ),
          );
        }
      } else {
        if (mounted) {
          ScaffoldMessenger.of(context).showSnackBar(
            const SnackBar(
              content: Text('Failed to start recording. Check permissions.'),
              duration: Duration(seconds: 3),
            ),
          );
        }
      }
    }
  }

  void _showRecordingsList() async {
    final recordings = await _screenRecorder.getSavedRecordings();
    if (!mounted) return;

    showDialog(
      context: context,
      builder: (context) => AlertDialog(
        title: const Text('Saved Recordings'),
        content: recordings.isEmpty
            ? const Text('No recordings found')
            : SizedBox(
                width: double.maxFinite,
                child: ListView.builder(
                  shrinkWrap: true,
                  itemCount: recordings.length,
                  itemBuilder: (context, index) {
                    final recording = recordings[index];
                    final fileName = recording.split('/').last;
                    return ListTile(
                      leading: const Icon(Icons.videocam),
                      title: Text(fileName),
                      subtitle: FutureBuilder<int>(
                        future: _screenRecorder.getRecordingSize(recording),
                        builder: (context, snapshot) {
                          if (snapshot.hasData) {
                            return Text(ScreenRecordingService.formatFileSize(snapshot.data!));
                          }
                          return const Text('');
                        },
                      ),
                      trailing: IconButton(
                        icon: const Icon(Icons.delete),
                        onPressed: () async {
                          final nav = Navigator.of(context);
                          await _screenRecorder.deleteRecording(recording);
                          nav.pop();
                          _showRecordingsList();
                        },
                      ),
                    );
                  },
                ),
              ),
        actions: [
          if (recordings.isNotEmpty)
            TextButton(
              onPressed: () async {
                final nav = Navigator.of(context);
                await _screenRecorder.deleteAllRecordings();
                nav.pop();
              },
              child: const Text('Delete All'),
            ),
          TextButton(
            onPressed: () => Navigator.of(context).pop(),
            child: const Text('Close'),
          ),
        ],
      ),
    );
  }

  @override
  void dispose() {
    _recordingTimer?.cancel();
    _stopMicStream();
    _eventSub?.cancel();
    _voice?.dispose();
    _textController.dispose();
    _audioPlayback.dispose();
    _screenRecorder.dispose();
    super.dispose();
  }

  @override
  Widget build(BuildContext context) {
    return Scaffold(
      appBar: AppBar(
        title: const Text('Ordera'),
        actions: [
          if (_screenRecorder.isRecording)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 8),
              child: Row(
                children: [
                  Container(
                    width: 12,
                    height: 12,
                    decoration: const BoxDecoration(
                      color: Colors.red,
                      shape: BoxShape.circle,
                    ),
                  ),
                  const SizedBox(width: 6),
                  Text(
                    _formatRecordingDuration(),
                    style: const TextStyle(fontSize: 14, fontWeight: FontWeight.w500),
                  ),
                ],
              ),
            ),
          Icon(
            _connected ? Icons.cloud_done : Icons.cloud_off,
            color: _connected ? Colors.green : Colors.grey,
          ),
          const SizedBox(width: 8),
          IconButton(
            icon: const Icon(Icons.video_library),
            tooltip: 'Saved Recordings',
            onPressed: _showRecordingsList,
          ),
          TextButton(
            onPressed: () async {
              final navigator = Navigator.of(context);
              await StorageService.clearAccessToken();
              if (!mounted) return;
              navigator.pushReplacementNamed('/');
            },
            child: const Text('Sign out'),
          ),
        ],
      ),
      body: Column(
        children: [
          if (_error != null)
            Padding(
              padding: const EdgeInsets.all(8),
              child: Text(_error!, style: TextStyle(color: Theme.of(context).colorScheme.error)),
            ),
          if (_connected && _micStreamSub != null)
            Padding(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 4),
              child: Row(
                children: [
                  Icon(_muted ? Icons.mic_off : Icons.mic, size: 18, color: Theme.of(context).colorScheme.primary),
                  const SizedBox(width: 6),
                  Text(
                    _muted ? 'Muted (tap to send voice)' : 'Listening…',
                    style: Theme.of(context).textTheme.bodySmall,
                  ),
                ],
              ),
            ),
          Expanded(
            child: ListView.builder(
              padding: const EdgeInsets.symmetric(horizontal: 16, vertical: 8),
              itemCount: _messages.length,
              itemBuilder: (context, i) {
                final m = _messages[i];
                return Align(
                  alignment: m.role == 'user' ? Alignment.centerRight : Alignment.centerLeft,
                  child: Container(
                    margin: const EdgeInsets.only(bottom: 8),
                    padding: const EdgeInsets.symmetric(horizontal: 12, vertical: 8),
                    decoration: BoxDecoration(
                      color: m.role == 'user'
                          ? Theme.of(context).colorScheme.primaryContainer
                          : Theme.of(context).colorScheme.surfaceContainerHighest,
                      borderRadius: BorderRadius.circular(12),
                    ),
                    child: Text(m.content),
                  ),
                );
              },
            ),
          ),
          Padding(
            padding: const EdgeInsets.all(16),
            child: Row(
              children: [
                Expanded(
                  child: TextField(
                    controller: _textController,
                    decoration: const InputDecoration(
                      hintText: 'Type a message...',
                      border: OutlineInputBorder(),
                    ),
                    textInputAction: TextInputAction.send,
                    onSubmitted: (_) => _sendText(),
                  ),
                ),
                const SizedBox(width: 8),
                IconButton.filled(
                  onPressed: _connected ? _sendText : null,
                  icon: const Icon(Icons.send),
                ),
                const SizedBox(width: 8),
                IconButton.filled(
                  onPressed: _connected ? () => setState(() => _muted = !_muted) : null,
                  icon: Icon(_muted ? Icons.mic_off : Icons.mic),
                  style: IconButton.styleFrom(
                    backgroundColor: _muted ? Theme.of(context).colorScheme.errorContainer : null,
                  ),
                ),
                const SizedBox(width: 8),
                IconButton.filled(
                  onPressed: _toggleScreenRecording,
                  icon: Icon(_screenRecorder.isRecording ? Icons.stop : Icons.fiber_manual_record),
                  tooltip: _screenRecorder.isRecording ? 'Stop Recording' : 'Start Screen Recording',
                  style: IconButton.styleFrom(
                    backgroundColor: _screenRecorder.isRecording
                        ? Colors.red
                        : Theme.of(context).colorScheme.secondaryContainer,
                  ),
                ),
              ],
            ),
          ),
        ],
      ),
    );
  }
}

class _Message {
  _Message({required this.role, required this.content});
  final String role;
  final String content;
}
