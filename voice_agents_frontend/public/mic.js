class Microphone extends AudioWorkletProcessor {
  constructor() {
    super()
    this.frame = new Int16Array(320)
    this.offset = 0
  }
  process(inputs) {
    for (const sample of inputs[0][0] || []) {
      this.frame[this.offset++] = Math.max(-32768, Math.min(32767, sample * 32768))
      if (this.offset === this.frame.length) {
        this.port.postMessage(this.frame.buffer)
        this.offset = 0
      }
    }
    return true
  }
}
registerProcessor('microphone', Microphone)
