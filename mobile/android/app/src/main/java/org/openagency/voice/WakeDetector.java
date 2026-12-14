package org.openagency.voice;

import java.nio.FloatBuffer;
import java.util.Arrays;
import java.util.Collections;

import ai.onnxruntime.OnnxTensor;
import ai.onnxruntime.OrtEnvironment;
import ai.onnxruntime.OrtException;
import ai.onnxruntime.OrtSession;

final class WakeDetector implements AutoCloseable {
    static final int HOP = 1280;
    static final String[] MODELS = {
        "melspectrogram.onnx", "embedding_model.onnx", "hey_jarvis_v0.1.onnx"
    };
    static final String[] CHECKSUMS = {
        "ba2b0e0f8b7b875369a2c89cb13360ff53bac436f2895cced9f479fa65eb176f",
        "70d164290c1d095d1d4ee149bc5e00543250a7316b59f31d056cff7bd3075c1f",
        "94a13cfe60075b132f6a472e7e462e8123ee70861bc3fb58434a73712ee0d2cb"
    };

    private final OrtEnvironment env = OrtEnvironment.getEnvironment();
    private final OrtSession[] sessions = new OrtSession[MODELS.length];
    private final float[] samples = new float[HOP + 480];
    private final float[] mel = new float[76 * 32];
    private final float[] embeddings = new float[16 * 96];
    private int hops;

    WakeDetector(byte[][] models) throws OrtException {
        try (var options = new OrtSession.SessionOptions()) {
            options.setIntraOpNumThreads(1);
            options.setInterOpNumThreads(1);
            for (int i = 0; i < models.length; i++) sessions[i] = env.createSession(models[i], options);
        } catch (OrtException error) {
            close();
            throw error;
        }
        reset();
    }

    boolean detect(short[] pcm) throws OrtException {
        for (int i = 0; i < HOP; i++) samples[480 + i] = pcm[i];
        float[] frames = predict(sessions[0], samples, 1, samples.length);
        System.arraycopy(samples, HOP, samples, 0, 480);
        System.arraycopy(mel, frames.length, mel, 0, mel.length - frames.length);
        for (int i = 0; i < frames.length; i++) mel[mel.length - frames.length + i] = frames[i] / 10 + 2;
        float[] embedding = predict(sessions[1], mel, 1, 76, 32, 1);
        System.arraycopy(embeddings, embedding.length, embeddings, 0, embeddings.length - embedding.length);
        System.arraycopy(embedding, 0, embeddings, embeddings.length - embedding.length, embedding.length);
        return ++hops >= 8 && predict(sessions[2], embeddings, 1, 16, 96)[0] >= 0.55f;
    }

    void reset() {
        Arrays.fill(samples, 0);
        Arrays.fill(mel, 1);
        Arrays.fill(embeddings, 0);
        hops = 0;
    }

    private float[] predict(OrtSession session, float[] data, long... shape) throws OrtException {
        String name = session.getInputNames().iterator().next();
        try (OnnxTensor input = OnnxTensor.createTensor(env, FloatBuffer.wrap(data), shape);
                var results = session.run(Collections.singletonMap(name, input))) {
            FloatBuffer values = ((OnnxTensor) results.get(0)).getFloatBuffer();
            float[] result = new float[values.remaining()];
            values.get(result);
            return result;
        }
    }

    @Override public void close() {
        for (OrtSession session : sessions) {
            if (session == null) continue;
            try { session.close(); } catch (OrtException ignored) { }
        }
    }
}
