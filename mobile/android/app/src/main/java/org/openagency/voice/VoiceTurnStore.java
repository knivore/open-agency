package org.openagency.voice;

import android.content.SharedPreferences;

import org.json.JSONArray;
import org.json.JSONException;
import org.json.JSONObject;

import java.util.LinkedHashMap;
import java.util.Map;

/** Checkpoints accepted turns in the current pairing. Raw microphone data stays in memory. */
final class VoiceTurnStore {
    static final String KEY = "voice_turns";
    private final SharedPreferences settings;
    private final String token;

    static final class Turn {
        final String origin;
        final String transcript;
        String cursor;
        String reply = "";
        String replyId;
        boolean spellable;
        String spellTarget = "";
        boolean pending = true;
        boolean audible = true;
        boolean workflowRunning;
        String workflowReview;
        String stage = "Agency is working";
        final Map<String, String> reviews = new LinkedHashMap<>();

        Turn(String origin, String transcript) {
            this.origin = origin;
            this.transcript = transcript;
            this.cursor = origin;
        }

        String reviewId() { return reviews.isEmpty() ? workflowReview : reviews.keySet().iterator().next(); }

        String waitingStage() {
            return !pending ? null : !reviews.isEmpty() ? "Waiting for approval in Assistant" :
                workflowReview != null ? "Waiting for approval in Workflow Runs" :
                workflowRunning ? "Workflow is running" : "Agency is working";
        }

        private JSONObject snapshot() throws JSONException {
            var queued = new JSONArray();
            for (var review : reviews.entrySet()) {
                queued.put(new JSONObject().put("id", review.getKey()).put("message", review.getValue()));
            }
            return new JSONObject().put("origin", origin).put("transcript", transcript).put("cursor", cursor)
                .put("reply", reply).put("replyId", replyId).put("spellable", spellable)
                .put("spellTarget", spellTarget).put("pending", pending)
                .put("workflowRunning", workflowRunning).put("workflowReview", workflowReview).put("reviews", queued);
        }

        private static Turn restore(JSONObject record) throws JSONException {
            var result = new Turn(record.getString("origin"), record.optString("transcript"));
            result.cursor = record.optString("cursor", result.origin);
            result.reply = record.optString("reply");
            result.replyId = record.isNull("replyId") ? null : record.getString("replyId");
            result.spellable = record.optBoolean("spellable");
            result.spellTarget = record.optString("spellTarget", "");
            result.pending = record.optBoolean("pending", true);
            result.workflowRunning = record.optBoolean("workflowRunning");
            result.workflowReview = record.isNull("workflowReview") ? null : record.getString("workflowReview");
            var queued = record.optJSONArray("reviews");
            if (queued != null) {
                for (int i = 0; i < queued.length(); i++) {
                    var review = queued.getJSONObject(i);
                    result.reviews.put(review.getString("id"), review.getString("message"));
                }
            }
            result.audible = false;
            result.stage = result.waitingStage();
            return result;
        }
    }

    static final class State {
        final Map<String, Turn> turns = new LinkedHashMap<>();
        String selectedOrigin;
    }

    VoiceTurnStore(SharedPreferences settings, String token) {
        this.settings = settings;
        this.token = token;
    }

    State load() {
        synchronized (settings) {
            var state = new State();
            if (!isCurrentPairing()) return state;
            String saved = settings.getString(KEY, null);
            if (saved == null) return state;
            try {
                var checkpoint = new JSONObject(saved);
                state.selectedOrigin = checkpoint.optString("selected");
                var items = checkpoint.getJSONArray("turns");
                for (int i = 0; i < items.length(); i++) {
                    var turn = Turn.restore(items.getJSONObject(i));
                    state.turns.put(turn.origin, turn);
                }
                return state;
            } catch (JSONException error) {
                return new State();
            }
        }
    }

    boolean save(Iterable<Turn> turns, Turn selected) {
        synchronized (settings) {
            if (!isCurrentPairing()) return true;
            try {
                var items = new JSONArray();
                for (Turn turn : turns) items.put(turn.snapshot());
                var checkpoint = new JSONObject().put("selected", selected == null ? null : selected.origin)
                    .put("turns", items);
                return settings.edit().putString(KEY, checkpoint.toString()).commit();
            } catch (JSONException error) {
                return false;
            }
        }
    }

    void forgetIfCurrent() {
        synchronized (settings) {
            if (isCurrentPairing()) settings.edit().clear().apply();
        }
    }

    private boolean isCurrentPairing() { return token.equals(settings.getString("token", null)); }
}
