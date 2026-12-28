package mn.shepherdsecurity.sheepshed;

import android.app.Activity;
import android.content.IntentSender;

import androidx.activity.result.ActivityResult;
import androidx.activity.result.ActivityResultLauncher;
import androidx.activity.result.IntentSenderRequest;
import androidx.activity.result.contract.ActivityResultContracts;

import com.getcapacitor.JSObject;
import com.getcapacitor.Plugin;
import com.getcapacitor.PluginCall;
import com.getcapacitor.PluginMethod;
import com.getcapacitor.annotation.CapacitorPlugin;
import com.google.android.gms.auth.api.identity.AuthorizationRequest;
import com.google.android.gms.auth.api.identity.AuthorizationResult;
import com.google.android.gms.auth.api.identity.Identity;
import com.google.android.gms.common.api.Scope;

import java.util.ArrayList;
import java.util.List;

/**
 * Native Google sign-in. Google blocks its sign-in page inside an app WebView, so the app asks Google's
 * Authorization API directly. The result is a one-time server auth code, which the web app sends to our
 * server (/auth/exchange), which sets the usual session cookie. Needs the Android OAuth client
 * (package mn.shepherdsecurity.sheepshed + the signing key's SHA-1) in Google Cloud.
 */
@CapacitorPlugin(name = "NativeSignIn")
public class NativeSignInPlugin extends Plugin {
    private ActivityResultLauncher<IntentSenderRequest> launcher;
    private PluginCall pending;

    @Override
    public void load() {
        // Registered while the activity is still being created, as Android requires
        launcher = getActivity().registerForActivityResult(new ActivityResultContracts.StartIntentSenderForResult(), this::onConsent);
    }

    /** signIn({ serverClientId, scope }) resolves { code } or rejects ("cancelled" if the person backs out). */
    @PluginMethod
    public void signIn(PluginCall call) {
        String serverClientId = call.getString("serverClientId");
        String scope = call.getString("scope");
        if (serverClientId == null || scope == null) { call.reject("serverClientId and scope are required"); return; }
        List<Scope> scopes = new ArrayList<>();
        for (String s : scope.split(" ")) scopes.add(new Scope(s));
        AuthorizationRequest request = AuthorizationRequest.builder()
                .setRequestedScopes(scopes)
                .requestOfflineAccess(serverClientId, true)   // true: always hand back a code that carries a refresh token
                .build();
        pending = call;
        Identity.getAuthorizationClient(getActivity()).authorize(request)
                .addOnSuccessListener(result -> {
                    if (result.hasResolution() && result.getPendingIntent() != null) {
                        // First time (or consent needed): Google shows its own account + consent screen
                        IntentSender sender = result.getPendingIntent().getIntentSender();
                        launcher.launch(new IntentSenderRequest.Builder(sender).build());
                    } else {
                        finish(result);
                    }
                })
                .addOnFailureListener(e -> fail("Google sign-in failed: " + e.getMessage()));
    }

    private void onConsent(ActivityResult result) {
        if (result.getResultCode() != Activity.RESULT_OK || result.getData() == null) { fail("cancelled"); return; }
        try {
            finish(Identity.getAuthorizationClient(getActivity()).getAuthorizationResultFromIntent(result.getData()));
        } catch (Exception e) {
            fail("Google sign-in failed: " + e.getMessage());
        }
    }

    private void finish(AuthorizationResult result) {
        PluginCall call = pending; pending = null;
        if (call == null) return;
        String code = result.getServerAuthCode();
        if (code == null) { call.reject("Google did not return a sign-in code"); return; }
        JSObject out = new JSObject();
        out.put("code", code);
        call.resolve(out);
    }

    private void fail(String message) {
        PluginCall call = pending; pending = null;
        if (call != null) call.reject(message);
    }
}
