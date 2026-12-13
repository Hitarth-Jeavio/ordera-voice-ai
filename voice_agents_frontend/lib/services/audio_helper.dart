import 'dart:async';
import 'dart:io';
import 'dart:typed_data';

import 'package:audioplayers/audioplayers.dart';
import 'package:path_provider/path_provider.dart';
import 'package:path/path.dart' as path;

/// Streams raw PCM16 audio from Deepgram TTS in near-real-time.
///
/// Audio is played chunk-by-chunk as it arrives rather than waiting for the
/// full response, giving immediate feedback while the agent is still speaking.
class AudioPlaybackHelper {
  AudioPlaybackHelper({this.sampleRate = 24000}) {
    _initAudioContext();
  }

  final int sampleRate;
  final _player = AudioPlayer();

  Future<void> _initAudioContext() async {
    try {
      await _player.setAudioContext(AudioContext(
        android: AudioContextAndroid(
          // Do NOT steal audio focus from the AudioRecorder. The mic must keep
          // recording while TTS plays — required for barge-in to work.
          audioFocus: AndroidAudioFocus.none,
        ),
      ));
    } catch (e) {
      print('[AudioHelper] Failed to set audio context: $e');
    }
  }

  final _buffer = <int>[];
  Completer<void>? _chunkCompleter;
  Completer<void>? _loopCompleter;
  StreamSubscription? _playerCompleteSub;

  // Bytes arriving within this window after clear() are stale — drop them.
  DateTime? _clearTimestamp;
  static const _cooldownMs = 300;

  // ~250 ms of audio before starting playback to avoid tiny fragments.
  int get _minChunkBytes => (sampleRate * 2 * 250) ~/ 1000;

  /// Add incoming PCM bytes. Starts playback once the initial buffer fills.
  void addBytes(List<int> bytes) {
    if (_clearTimestamp != null) {
      if (DateTime.now().difference(_clearTimestamp!).inMilliseconds < _cooldownMs) {
        return; // still in cooldown — drop stale bytes from interrupted response
      }
      _clearTimestamp = null;
    }
    _buffer.addAll(bytes);
    if (_loopCompleter == null && _buffer.length >= _minChunkBytes) {
      _startLoop();
    }
  }

  /// Barge-in: stop playback, discard buffer, and open a cooldown window so
  /// in-flight bytes from the interrupted response are also silently dropped.
  Future<void> clear() async {
    _clearTimestamp = DateTime.now();
    _buffer.clear();
    await _player.stop();
    if (_chunkCompleter != null && !_chunkCompleter!.isCompleted) {
      _chunkCompleter!.complete();
    }
  }

  /// Play any remaining buffered audio and wait for it to finish.
  /// Call this on AgentAudioDone to ensure the last fragment is heard.
  Future<void> flush() async {
    if (_buffer.isEmpty && _loopCompleter == null) return;
    if (_loopCompleter == null && _buffer.isNotEmpty) _startLoop();
    await _loopCompleter?.future;
  }

  void dispose() {
    _buffer.clear();
    if (_chunkCompleter != null && !_chunkCompleter!.isCompleted) {
      _chunkCompleter!.complete();
    }
    if (_loopCompleter != null && !_loopCompleter!.isCompleted) {
      _loopCompleter!.complete();
    }
    _playerCompleteSub?.cancel();
    _player.dispose();
  }

  void _startLoop() {
    _loopCompleter = Completer<void>();
    _runLoop();
  }

  Future<void> _runLoop() async {
    try {
      while (_buffer.isNotEmpty) {
        final pcm = Uint8List.fromList(_buffer);
        _buffer.clear();
        await _playChunk(pcm);
      }
    } finally {
      _playerCompleteSub?.cancel();
      _playerCompleteSub = null;
      final c = _loopCompleter;
      _loopCompleter = null;
      if (c != null && !c.isCompleted) c.complete();
    }
  }

  Future<void> _playChunk(Uint8List pcm) async {
    final dir = await getTemporaryDirectory();
    final ts = DateTime.now().millisecondsSinceEpoch;
    final wavPath = path.join(dir.path, 'agent_$ts.wav');
    await File(wavPath).writeAsBytes(_pcmToWav(pcm, sampleRate));

    _chunkCompleter = Completer<void>();
    _playerCompleteSub?.cancel();
    _playerCompleteSub = _player.onPlayerComplete.listen((_) {
      if (_chunkCompleter != null && !_chunkCompleter!.isCompleted) {
        _chunkCompleter!.complete();
      }
    });

    await _player.play(DeviceFileSource(wavPath));
    await _chunkCompleter!.future;
    _chunkCompleter = null;

    try { await File(wavPath).delete(); } catch (_) {}
  }

  static Uint8List _pcmToWav(Uint8List pcm, int sampleRate) {
    const numChannels = 1;
    const bitsPerSample = 16;
    final byteRate = sampleRate * numChannels * (bitsPerSample >> 3);
    final dataSize = pcm.length;
    const headerSize = 44;
    final out = ByteData(headerSize + dataSize);

    // RIFF header
    out.setUint8(0, 0x52); out.setUint8(1, 0x49); out.setUint8(2, 0x46); out.setUint8(3, 0x46);
    out.setUint32(4, headerSize + dataSize - 8, Endian.little);
    // WAVE marker
    out.setUint8(8, 0x57); out.setUint8(9, 0x41); out.setUint8(10, 0x56); out.setUint8(11, 0x45);
    // fmt chunk
    out.setUint8(12, 0x66); out.setUint8(13, 0x6d); out.setUint8(14, 0x74); out.setUint8(15, 0x20);
    out.setUint32(16, 16, Endian.little);
    out.setUint16(20, 1, Endian.little);         // PCM
    out.setUint16(22, numChannels, Endian.little);
    out.setUint32(24, sampleRate, Endian.little);
    out.setUint32(28, byteRate, Endian.little);
    out.setUint16(32, (numChannels * bitsPerSample) >> 3, Endian.little);
    out.setUint16(34, bitsPerSample, Endian.little);
    // data chunk
    out.setUint8(36, 0x64); out.setUint8(37, 0x61); out.setUint8(38, 0x74); out.setUint8(39, 0x61);
    out.setUint32(40, dataSize, Endian.little);
    for (var i = 0; i < pcm.length; i++) {
      out.setUint8(headerSize + i, pcm[i]);
    }
    return out.buffer.asUint8List();
  }
}
