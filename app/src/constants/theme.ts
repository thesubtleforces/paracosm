import { Platform } from 'react-native';

/** The colours a screen is drawn in: the app's own, or a story's (src/lib/look.tsx). */
export type Palette = {
  background: string;
  surface: string;
  raised: string;
  line: string;
  text: string;
  muted: string;
  accent: string;
  onAccent: string;
  danger: string;
  tile: string;
  /** A light page with dark words: a sunlit story. Everything else is a dark page. */
  light: boolean;
};

/**
 * The look, as the owner chose it on the board (docs/design/BRAND.md).
 *
 * By itself the app is quiet: ink, and lamplight for what can be tapped. Inside a story it
 * takes that story's own colours; these are what it wears everywhere else.
 */
export const Colors = {
  background: '#12141B',
  surface: '#1B1E28',
  /** A surface that is pressed, chosen or stands a little forward. */
  raised: '#242836',
  line: '#2E3240',
  text: '#EEEAE0',
  muted: '#A8ACB8',
  /** Lamplight: the mark, what can be tapped, the move that is yours. */
  accent: '#F6DFA8',
  onAccent: '#1B1D24',
  danger: '#F0907A',
  /** The ground the mark stands on. */
  tile: '#171A23',
  light: false,
} as const satisfies Palette;

/**
 * Two typefaces, each with its work. The book face is for what the Game Master tells: a
 * scene, and what it says outside one. The clean face is for everything tapped or read at
 * a glance. Each weight is a file of its own, so a style names its face and never a
 * weight: asking a single file for bold gets a smeared imitation of it.
 *
 * In a browser a face is fetched, and until it arrives (or if it never does) the browser
 * sets the words in whatever comes next in the list. So on the web each name is followed
 * by faces every device has, of the same kind. A phone takes one name and no list.
 */
const WEB = Platform.OS === 'web';
const serif = (face: string) => (WEB ? `${face}, Georgia, 'Times New Roman', serif` : face);
const clean = (face: string) =>
  WEB ? `${face}, system-ui, -apple-system, 'Segoe UI', Roboto, 'Helvetica Neue', sans-serif` : face;

export const Fonts = {
  book: serif('Newsreader_400Regular'),
  bookItalic: serif('Newsreader_400Regular_Italic'),
  bookMedium: serif('Newsreader_500Medium'),
  sans: clean('InstrumentSans_400Regular'),
  sansMedium: clean('InstrumentSans_500Medium'),
  sansBold: clean('InstrumentSans_600SemiBold'),
  /** Columns that must line up: a hero's sheet. */
  mono: 'monospace',
} as const;

export const Spacing = { half: 2, one: 4, two: 8, three: 16, four: 24, five: 32 } as const;
export const MaxContentWidth = 640;
