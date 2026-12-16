/**
 * A picture, a clip or a voice from the story, shown where it is read.
 *
 * A picture the game keeps for a player is fetched with their sign-in, because it is
 * theirs alone. A clip or a voice costs nothing until it is asked for: its player is made
 * when "Watch" or "Listen" is tapped, so a long story is not a screen full of players.
 */

import { setAudioModeAsync, useAudioPlayer, useAudioPlayerStatus } from 'expo-audio';
import { useVideoPlayer, VideoView } from 'expo-video';
import { useEffect, useState } from 'react';
import { Image } from 'react-native';

import { Button } from '@/components/ui';
import { makeStyles } from '@/lib/look';
import { usePictureSource } from '@/lib/picture';

export { usePictureSource };

export function Picture({ uri, token, label }: { uri: string; token: string; label: string }) {
  const styles = useStyles();
  const source = usePictureSource(uri, token);
  return (
    <Image
      testID="picture"
      source={source ?? undefined}
      style={styles.picture}
      resizeMode="cover"
      accessibilityLabel={label}
    />
  );
}

function ClipPlayer({ uri }: { uri: string }) {
  const styles = useStyles();
  const player = useVideoPlayer(uri, (made) => {
    made.loop = false;
    made.play(); // they asked to watch it
  });
  return <VideoView testID="clip" player={player} style={styles.clip} nativeControls contentFit="contain" />;
}

/** A few seconds of the scene in motion. Nothing is fetched until it is asked for. */
export function Clip({ uri }: { uri: string }) {
  const [open, setOpen] = useState(false);
  if (!open) return <Button testID="watch" label="Watch" onPress={() => setOpen(true)} />;
  return <ClipPlayer uri={uri} />;
}

function VoicePlayer({ uri }: { uri: string }) {
  const player = useAudioPlayer(uri);
  const status = useAudioPlayerStatus(player);

  useEffect(() => {
    // They asked to hear it: it plays even with the phone's ringer switched off.
    void setAudioModeAsync({ playsInSilentMode: true }).catch(() => undefined);
    player.play();
  }, [player]);

  const label = status.playing ? 'Pause' : status.didJustFinish ? 'Listen again' : 'Listen';
  return (
    <Button
      testID="voice"
      label={label}
      onPress={() => {
        if (status.playing) {
          player.pause();
          return;
        }
        if (status.didJustFinish) void player.seekTo(0);
        player.play();
      }}
    />
  );
}

/** The scene read aloud. Nothing is fetched until it is asked for. */
export function Voice({ uri }: { uri: string }) {
  const [open, setOpen] = useState(false);
  if (!open) return <Button testID="listen" label="Listen" onPress={() => setOpen(true)} />;
  return <VoicePlayer uri={uri} />;
}

const useStyles = makeStyles((colours) => ({
  picture: { width: '100%', aspectRatio: 4 / 3, borderRadius: 10, backgroundColor: colours.raised },
  clip: { width: '100%', aspectRatio: 16 / 9, borderRadius: 10, backgroundColor: colours.raised },
}));
