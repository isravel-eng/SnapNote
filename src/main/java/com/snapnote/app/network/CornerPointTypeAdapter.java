package com.snapnote.app.network;

import com.google.gson.TypeAdapter;
import com.google.gson.stream.JsonReader;
import com.google.gson.stream.JsonToken;
import com.google.gson.stream.JsonWriter;

import java.io.IOException;

/**
 * Gson adapter that serializes {@link CornerPoint} as {@code [x, y]} (matching the FastAPI
 * backend's strict corner shape validation) and deserializes either pair array form
 * ({@code [x, y]}) or object form ({@code {"x": ..., "y": ...}}).
 */
public class CornerPointTypeAdapter extends TypeAdapter<CornerPoint> {

    @Override
    public void write(JsonWriter out, CornerPoint value) throws IOException {
        if (value == null) {
            out.nullValue();
            return;
        }
        out.beginArray();
        out.value(value.x);
        out.value(value.y);
        out.endArray();
    }

    @Override
    public CornerPoint read(JsonReader in) throws IOException {
        JsonToken token = in.peek();
        if (token == JsonToken.NULL) {
            in.nextNull();
            return null;
        }
        if (token == JsonToken.BEGIN_ARRAY) {
            in.beginArray();
            float x = (float) in.nextDouble();
            float y = (float) in.nextDouble();
            while (in.hasNext()) {
                in.skipValue();
            }
            in.endArray();
            return new CornerPoint(x, y);
        }
        if (token == JsonToken.BEGIN_OBJECT) {
            float x = Float.NaN;
            float y = Float.NaN;
            in.beginObject();
            while (in.hasNext()) {
                String name = in.nextName();
                if ("x".equals(name)) {
                    x = (float) in.nextDouble();
                } else if ("y".equals(name)) {
                    y = (float) in.nextDouble();
                } else {
                    in.skipValue();
                }
            }
            in.endObject();
            return new CornerPoint(x, y);
        }
        in.skipValue();
        return null;
    }
}
