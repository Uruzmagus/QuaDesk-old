package app.quadesk;

import android.media.AudioAttributes;
import android.media.AudioFormat;
import android.media.AudioTrack;
import android.media.MediaCodec;
import android.media.MediaFormat;

import java.nio.ByteBuffer;
import java.nio.ByteOrder;
import java.nio.charset.StandardCharsets;

/** Звук ПК: Opus 48 кГц стерео. */
final class Sound {
    private MediaCodec codec;
    private AudioTrack track;
    private long pts;
    private boolean broken;

    synchronized void play(byte[] opus) {
        if (broken) return;
        try {
            if (codec == null) open();
            int i = codec.dequeueInputBuffer(5_000);
            if (i >= 0) {
                ByteBuffer b = codec.getInputBuffer(i);
                b.clear();
                b.put(opus);
                codec.queueInputBuffer(i, 0, opus.length, pts, 0);
                pts += 20_000;
            }
            MediaCodec.BufferInfo info = new MediaCodec.BufferInfo();
            int o;
            while ((o = codec.dequeueOutputBuffer(info, 0)) != MediaCodec.INFO_TRY_AGAIN_LATER) {
                if (o < 0) continue;
                ByteBuffer pcm = codec.getOutputBuffer(o);
                pcm.position(info.offset).limit(info.offset + info.size);
                // Не ждём: если звук копится, лишнее пропадает и не задерживает экран
                track.write(pcm, info.size, AudioTrack.WRITE_NON_BLOCKING);
                codec.releaseOutputBuffer(o, false);
            }
        } catch (Exception e) {
            release();
            broken = true;
        }
    }

    private void open() throws Exception {
        MediaFormat f = MediaFormat.createAudioFormat("audio/opus", 48000, 2);
        ByteBuffer head = ByteBuffer.allocate(19).order(ByteOrder.LITTLE_ENDIAN);
        head.put("OpusHead".getBytes(StandardCharsets.US_ASCII)).put((byte) 1).put((byte) 2)
                .putShort((short) 0).putInt(48000).putShort((short) 0).put((byte) 0).flip();
        f.setByteBuffer("csd-0", head);
        for (String k : new String[]{"csd-1", "csd-2"}) {
            ByteBuffer z = ByteBuffer.allocate(8).order(ByteOrder.nativeOrder());
            z.putLong(0).flip();
            f.setByteBuffer(k, z);
        }
        codec = MediaCodec.createDecoderByType("audio/opus");
        codec.configure(f, null, null, 0);
        codec.start();
        int min = AudioTrack.getMinBufferSize(48000, AudioFormat.CHANNEL_OUT_STEREO, AudioFormat.ENCODING_PCM_16BIT);
        track = new AudioTrack.Builder()
                .setAudioAttributes(new AudioAttributes.Builder().setUsage(AudioAttributes.USAGE_MEDIA)
                        .setContentType(AudioAttributes.CONTENT_TYPE_MOVIE).build())
                .setAudioFormat(new AudioFormat.Builder().setSampleRate(48000)
                        .setEncoding(AudioFormat.ENCODING_PCM_16BIT)
                        .setChannelMask(AudioFormat.CHANNEL_OUT_STEREO).build())
                .setBufferSizeInBytes(Math.max(min, 48000 * 4 * 160 / 1000)).build();
        track.play();
    }

    synchronized void release() {
        broken = false;
        if (codec != null) codec.release();
        if (track != null) track.release();
        codec = null;
        track = null;
    }
}
