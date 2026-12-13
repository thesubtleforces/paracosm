/**
 * Apple's own "Sign in with Apple" button, as Apple draws it. Apple asks that this button
 * is theirs and not one of the app's, so it is.
 */

import * as AppleAuthentication from 'expo-apple-authentication';
import { StyleSheet } from 'react-native';

export function AppleButton({ onPress }: { onPress: () => void }) {
  return (
    <AppleAuthentication.AppleAuthenticationButton
      buttonType={AppleAuthentication.AppleAuthenticationButtonType.SIGN_IN}
      buttonStyle={AppleAuthentication.AppleAuthenticationButtonStyle.WHITE}
      cornerRadius={12}
      style={styles.button}
      onPress={onPress}
    />
  );
}

const styles = StyleSheet.create({
  button: { height: 48, width: '100%' },
});
