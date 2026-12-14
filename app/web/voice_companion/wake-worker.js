// OpenWakeWord v0.5.1 takes signed 16 kHz PCM in 80 ms hops.
// Each hop produces mel frames, one 96-value speech embedding, then a wake score.
const samplesPerHop = 1280;
const overlap = new Float32Array(480);
const melWindow = new Float32Array(76 * 32).fill(1);
const embeddings = new Float32Array(16 * 96);
const asset = new URL('./wake/', import.meta.url).href;
let ort, melModel, encoder, classifier;
let hops = 0;
let processing = Promise.resolve();

async function load() {
  ort = await import(asset + 'ort.wasm.min.mjs');
  ort.env.wasm.numThreads = 1;
  ort.env.wasm.wasmPaths = asset;
  const options = {executionProviders: ['wasm'], logSeverityLevel: 3};
  [melModel, encoder, classifier] = await Promise.all(
    ['melspectrogram.onnx', 'embedding_model.onnx', 'hey_jarvis_v0.1.onnx']
      .map((file) => ort.InferenceSession.create(asset + file, options)),
  );
}

async function predict(session, data, shape) {
  const input = new ort.Tensor('float32', data, shape);
  try {
    const output = await session.run({[session.inputNames[0]]: input});
    const tensor = output[session.outputNames[0]];
    try { return Float32Array.from(tensor.data); }
    finally { tensor.dispose(); }
  } finally {
    input.dispose();
  }
}

async function detect(bytes) {
  const pcm = new DataView(bytes);
  const samples = new Float32Array(overlap.length + samplesPerHop);
  samples.set(overlap);
  for (let index = 0; index < samplesPerHop; index++) {
    samples[overlap.length + index] = pcm.getInt16(index * 2, true);
  }
  overlap.set(samples.subarray(samples.length - overlap.length));
  const frames = await predict(melModel, samples, [1, samples.length]);
  melWindow.copyWithin(0, frames.length);
  for (let index = 0; index < frames.length; index++) {
    melWindow[melWindow.length - frames.length + index] = frames[index] / 10 + 2;
  }
  const embedding = await predict(encoder, melWindow, [1, 76, 32, 1]);
  embeddings.copyWithin(0, embedding.length);
  embeddings.set(embedding, embeddings.length - embedding.length);
  if (++hops < 8) return false;
  const [score] = await predict(classifier, embeddings, [1, 16, 96]);
  return score >= 0.55;
}

self.onmessage = ({data}) => {
  processing = processing.then(async () => {
    const wake = await detect(data);
    if (wake) reset();
    self.postMessage({type: wake ? 'wake' : 'idle'});
  }).catch(() => self.postMessage({type: 'failed'}));
};

function reset() {
  overlap.fill(0);
  melWindow.fill(1);
  embeddings.fill(0);
  hops = 0;
}

load().then(() => self.postMessage({type: 'ready'}), () => self.postMessage({type: 'unavailable'}));
