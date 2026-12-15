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
import { Image, type ImageSourcePropType, Platform } from 'react-native';

import { Button } from '@/components/ui';
import { makeStyles } from '@/lib/look';

/** Pictures at this address are a player's own, and are asked for as that player. */
const KEPT = '/v1/kept/';

/** What to hand the picture, or null while a browser is still fetching it. */
export function usePictureSource(uri: string, token: string): ImageSourcePropType | null {
  const own = uri.includes(KEPT);
  const [fetched, setFetched] = useState('');

  useEffect(() => {
    // A browser's own picture tag cannot say who is asking, so the picture is fetched
    // with the sign-in and shown from memory. A phone's can, and needs none of this.
    if (!own || Platform.OS !== 'web' || !token) return undefined;
    let live = true;
    let made = '';
    fetch(uri, { headers: { Authorization: `Bearer ${token}` } })
      .then((answer) => (answer.ok ? answer.blob() : Promise.reject(new Error('gone'))))
      .then((blob) => {
        made = URL.createObjectURL(blob);
        if (live) setFetched(made);
        else URL.revokeObjectURL(made);
      })
      .catch(() => undefined);
    return () => {
      live = false;
      if (made) URL.revokeObjectURL(made);
    };
  }, [uri, token, own]);

  if (!own) return { uri };
  if (Platform.OS === 'web') return fetched ? { uri: fetched } : null;
  return { uri, headers: { Authorization: `Bearer ${token}` } };
}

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
