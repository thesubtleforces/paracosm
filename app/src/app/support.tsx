import { Body, Muted, Screen, Title } from '@/components/ui';

export default function SupportPage() {
  return (
    <Screen>
      <Title>Help and contact</Title>
      <Body>
        The quickest way to reach the person who makes Paracosm is from inside the game. A
        person reads every note and answers.
      </Body>
      <Muted>In the app: More, then Community, then "Tell the maker one thing".</Muted>
      <Muted>In Telegram: /support for help, /paysupport about a payment, /report about a scene.</Muted>
      <Body>To delete your account and everything in it: Settings in the app, or /deletemydata in Telegram.</Body>
      <Muted>
        If you are in crisis, please contact your local emergency number or a crisis line
        where you live. The game is a story, and cannot help the way a person can.
      </Muted>
    </Screen>
  );
}
