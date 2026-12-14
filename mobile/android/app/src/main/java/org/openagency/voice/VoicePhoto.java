package org.openagency.voice;

import android.content.ContentResolver;
import android.graphics.Bitmap;
import android.graphics.ImageDecoder;
import android.net.Uri;

import java.io.ByteArrayOutputStream;
import java.io.IOException;

final class VoicePhoto {
    private static final int MAX_SIDE = 1600;
    private static final int MAX_BYTES = 1_500_000;

    final Bitmap preview;
    final byte[] jpeg;

    private VoicePhoto(Bitmap preview, byte[] jpeg) {
        this.preview = preview;
        this.jpeg = jpeg;
    }

    static VoicePhoto read(ContentResolver resolver, Uri uri) throws IOException {
        if (uri == null || !"content".equals(uri.getScheme())) throw new IOException("Choose one photo.");
        Bitmap image = ImageDecoder.decodeBitmap(ImageDecoder.createSource(resolver, uri), (decoder, info, source) -> {
            decoder.setAllocator(ImageDecoder.ALLOCATOR_SOFTWARE);
            int width = info.getSize().getWidth();
            int height = info.getSize().getHeight();
            int side = Math.max(width, height);
            if (side > MAX_SIDE) decoder.setTargetSize(
                (int) Math.max(1, (long) width * MAX_SIDE / side),
                (int) Math.max(1, (long) height * MAX_SIDE / side));
        });
        var buffer = new ByteArrayOutputStream();
        for (int quality = 88; quality >= 58; quality -= 10) {
            buffer.reset();
            if (image.compress(Bitmap.CompressFormat.JPEG, quality, buffer) && buffer.size() <= MAX_BYTES) {
                return new VoicePhoto(image, buffer.toByteArray());
            }
        }
        throw new IOException("Choose a smaller photo.");
    }
}
