/**
 * The app's drawn icons: one weight, round ends, a 24 grid. Each is a few strokes.
 * A part marked solid is filled; every other part is a line.
 *
 * The first group is the app's own (its places, the goal, the clock, the roll). The second
 * is what a choice is: one for each kind of thing a hero does, a plain mark for anything
 * else, and two that only the game gives: a decision the finale puts, and the way to
 * refuse. The kinds are the game's list (engine/src/paracosm/game/kinds.py), and one of
 * its tests holds this file to it.
 */
export type IconPart =
  | { t: 'path'; d: string; solid?: boolean }
  | { t: 'circle'; cx: number; cy: number; r: number; solid?: boolean }
  | { t: 'rect'; x: number; y: number; width: number; height: number; rx?: number; solid?: boolean };

export const ICONS = {
  "hero": [{"t":"circle","cx":12,"cy":8,"r":3.5},{"t":"path","d":"M5 20c.6-4 3.3-6.5 7-6.5s6.400 2.500 7 6.500"}],
  "shelf": [{"t":"path","d":"M3.5 20.5h17"},{"t":"rect","x":5,"y":7.5,"width":3.8,"height":13,"rx":0.8},{"t":"rect","x":10.2,"y":4.5,"width":3.8,"height":16,"rx":0.8},{"t":"path","d":"M15.6 20.5 17.8 7.9l3.2.6-2.2 12"}],
  "story": [{"t":"path","d":"M6 21V10a6 6 0 0 1 12 0v11"},{"t":"path","d":"M3 21h18"},{"t":"path","d":"M10 21v-9a2 2 0 0 1 4 0v9"}],
  "table": [{"t":"path","d":"M3 6.5 9 4l6 2.5L21 4v13.5L15 20l-6-2.5L3 20z"},{"t":"path","d":"M9 4v13.5"},{"t":"path","d":"M15 6.5V20"}],
  "passport": [{"t":"rect","x":5.0,"y":3.0,"width":14.0,"height":18.0,"rx":2.5},{"t":"path","d":"M9.5 14v-3.5a2.5 2.5 0 0 1 5 0V14z"},{"t":"path","d":"M9 17.5h6"}],
  "community": [{"t":"path","d":"M4 6.5A2.5 2.5 0 0 1 6.5 4h8A2.5 2.5 0 0 1 17 6.5v4A2.5 2.5 0 0 1 14.5 13H10l-3.5 3v-3A2.5 2.5 0 0 1 4 10.5z"},{"t":"path","d":"M17 9h.5A2.5 2.5 0 0 1 20 11.500v3a2.5 2.5 0 0 1-2 2.450V20l-3-3h-3"}],
  "more": [{"t":"circle","cx":5.5,"cy":12.0,"r":1.3,"solid":true},{"t":"circle","cx":12.0,"cy":12.0,"r":1.3,"solid":true},{"t":"circle","cx":18.5,"cy":12.0,"r":1.3,"solid":true}],
  "goal": [{"t":"path","d":"M6 21V4"},{"t":"path","d":"M6 5h10.5l-2.200 3.500 2.200 3.500H6"}],
  "clock": [{"t":"path","d":"M7 3h10"},{"t":"path","d":"M7 21h10"},{"t":"path","d":"M8 3v3.500a4 4 0 0 0 1.600 3.200L12 12l2.400-2.300A4 4 0 0 0 16 6.500V3"},{"t":"path","d":"M8 21v-3.500a4 4 0 0 1 1.600-3.200L12 12l2.400 2.300a4 4 0 0 1 1.600 3.200V21"}],
  "roll": [{"t":"path","d":"M12 2.800 20 7.400v9.200l-8 4.600-8-4.600V7.400z"},{"t":"path","d":"M12 7.500 16.500 15h-9z"},{"t":"path","d":"M12 2.800v4.700"},{"t":"path","d":"M4 16.600 7.500 15"},{"t":"path","d":"M20 16.600 16.500 15"}],
  "back": [{"t":"path","d":"M14.500 5 8 12l6.500 7"}],
  "send": [{"t":"path","d":"M12 19V5.500"},{"t":"path","d":"M6 11l6-6 6 6"}],
  "pen": [{"t":"path","d":"M4 20l1-4.200L16.300 4.500a2 2 0 0 1 2.800 0l.400.400a2 2 0 0 1 0 2.800L8.200 19z"},{"t":"path","d":"M14 7l3 3"}],
  "share": [{"t":"path","d":"M12 15V4"},{"t":"path","d":"M8 8l4-4 4 4"},{"t":"path","d":"M5 12v6a2 2 0 0 0 2 2h10a2 2 0 0 0 2-2v-6"}],
  "harm": [{"t":"path","d":"M12 20.500s-7.500-4.400-7.500-10A4.300 4.300 0 0 1 12 7.900a4.300 4.300 0 0 1 7.500 2.600c0 5.600-7.500 10-7.500 10z"},{"t":"path","d":"M12.500 8.500 10.500 12h3l-2 3.500"}],
  "trouble": [{"t":"path","d":"M12 3.500 21.500 20h-19z"},{"t":"path","d":"M12 10v4.500"},{"t":"circle","cx":12.0,"cy":17.3,"r":0.7,"solid":true}],
  "check": [{"t":"path","d":"M5 12.500 10 17.500 19.500 7"}],
  "look": [{"t":"path","d":"M2.500 12S6 5.500 12 5.500 21.500 12 21.500 12 18 18.500 12 18.500 2.500 12 2.500 12z"},{"t":"circle","cx":12.0,"cy":12.0,"r":3.0}],
  "search": [{"t":"circle","cx":10.5,"cy":10.5,"r":6.0},{"t":"path","d":"M15 15l5.500 5.500"}],
  "talk": [{"t":"path","d":"M4 7a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3h-5l-4.500 4v-4H7a3 3 0 0 1-3-3z"}],
  "persuade": [{"t":"path","d":"M4 7a3 3 0 0 1 3-3h10a3 3 0 0 1 3 3v6a3 3 0 0 1-3 3h-5l-4.500 4v-4H7a3 3 0 0 1-3-3z"},{"t":"path","d":"M12 13.200s-3.200-1.900-3.200-4.100a1.800 1.800 0 0 1 3.200-1.100 1.800 1.800 0 0 1 3.200 1.100c0 2.200-3.200 4.100-3.200 4.100z"}],
  "trick": [{"t":"path","d":"M3.500 7.500c3 1.200 5.500 1.200 8.500 0 3 1.200 5.500 1.200 8.500 0 0 6-3 10.500-8.500 10.500S3.500 13.500 3.500 7.500z"},{"t":"path","d":"M7.500 11.500h2.500"},{"t":"path","d":"M14 11.500h2.500"},{"t":"path","d":"M9.500 14.800c1.600 1 3.400 1 5 0"}],
  "sneak": [{"t":"path","d":"M2.500 12S6 5.500 12 5.500c1.500 0 2.800.400 4 1"},{"t":"path","d":"M21.500 12S18 18.500 12 18.500c-1.500 0-2.800-.400-4-1"},{"t":"path","d":"M4 20 20 4"},{"t":"path","d":"M19 9.500a12 12 0 0 1 2.500 2.500"},{"t":"path","d":"M5 14.500A12 12 0 0 1 2.500 12"}],
  "go": [{"t":"path","d":"M4 12h15"},{"t":"path","d":"M13.500 6l6 6-6 6"}],
  "climb": [{"t":"path","d":"M8 3v18"},{"t":"path","d":"M16 3v18"},{"t":"path","d":"M8 7h8"},{"t":"path","d":"M8 12h8"},{"t":"path","d":"M8 17h8"}],
  "run": [{"t":"path","d":"M9 12h11"},{"t":"path","d":"M15 6.500l5.500 5.500-5.500 5.500"},{"t":"path","d":"M3 8h5"},{"t":"path","d":"M3 16h5"},{"t":"path","d":"M2 12h3.500"}],
  "fight": [{"t":"path","d":"M20 4 9.500 14.500"},{"t":"path","d":"M20 4h-3.500"},{"t":"path","d":"M20 4v3.500"},{"t":"path","d":"M6.500 11.500l6 6"},{"t":"path","d":"M9.500 14.500 5.500 18.500"},{"t":"circle","cx":4.6,"cy":19.4,"r":1.1}],
  "guard": [{"t":"path","d":"M12 3 4.500 5.800v5.700c0 4.500 3.200 7.800 7.500 9.500 4.300-1.700 7.500-5 7.500-9.500V5.800z"}],
  "use": [{"t":"path","d":"M14.500 6.500a4.500 4.500 0 0 0-5.800 5.800L3.500 17.500l3 3 5.200-5.200a4.500 4.500 0 0 0 5.800-5.800l-2.700 2.700-2.500-.500-.500-2.500z"}],
  "make": [{"t":"path","d":"M6 4.500h9.500A2.500 2.500 0 0 1 18 7v2.500H6z"},{"t":"path","d":"M12 9.500v11"}],
  "open": [{"t":"circle","cx":8.0,"cy":15.5,"r":4.0},{"t":"path","d":"M11 12.500 19.500 4"},{"t":"path","d":"M16 7.500l2.500 2.500"},{"t":"path","d":"M18.500 5l2 2"}],
  "read": [{"t":"path","d":"M12 6.500C10 5 7 4.500 3.500 5v13c3.500-.500 6.500 0 8.500 1.500 2-1.500 5-2 8.500-1.500V5C17 4.500 14 5 12 6.500z"},{"t":"path","d":"M12 6.500v13"}],
  "think": [{"t":"path","d":"M9 17.500h6"},{"t":"path","d":"M10 20.500h4"},{"t":"path","d":"M8.500 14.500a6 6 0 1 1 7 0c-.700.600-1 1.300-1 2v1h-5v-1c0-.700-.300-1.400-1-2z"}],
  "rest": [{"t":"path","d":"M19.500 14.500A8 8 0 0 1 9.500 4.500a8 8 0 1 0 10 10z"}],
  "heal": [{"t":"path","d":"M12 20.500s-7.500-4.400-7.500-10A4.300 4.300 0 0 1 12 7.900a4.300 4.300 0 0 1 7.500 2.600c0 5.600-7.500 10-7.500 10z"},{"t":"path","d":"M12 10.500v5"},{"t":"path","d":"M9.500 13h5"}],
  "trade": [{"t":"circle","cx":8.5,"cy":8.5,"r":4.5},{"t":"path","d":"M12.200 11.200a4.500 4.500 0 1 1-1 1"},{"t":"circle","cx":15.5,"cy":15.5,"r":4.5}],
  "steer": [{"t":"path","d":"M12 3v14"},{"t":"path","d":"M12 4.500C16.500 6 18.500 10 18.500 15H12"},{"t":"path","d":"M12 7c-3 1.500-5 4.500-5.500 8H12"},{"t":"path","d":"M3.500 18.500c1.500 1.500 3 1.500 4.500 0 1.500 1.500 3 1.500 4.500 0 1.500 1.500 3 1.500 4.500 0 1.200 1.200 2.400 1.400 3.500.600"}],
  "other": [{"t":"path","d":"M12 4l8 8-8 8-8-8z"}],
  "decide": [{"t":"path","d":"M12 20.500v-6.500"},{"t":"path","d":"M12 14C12 10 9 9 6 5.500"},{"t":"path","d":"M12 14c0-4 3-5 6-8.500"},{"t":"path","d":"M5.500 9.200V5.500h3.700"},{"t":"path","d":"M14.800 5.500h3.700v3.700"}],
  "refuse": [{"t":"path","d":"M7 20.500V10.250a4.750 4.750 0 0 1 9.500 0V17"},{"t":"path","d":"M13 13.750 16.500 17.250 20 13.750"}],
} as const satisfies Record<string, readonly IconPart[]>;

export type IconName = keyof typeof ICONS;

/** The kinds of thing a hero does, each with the word a reader hears for it. */
export const KINDS: readonly (readonly [IconName, string])[] = [["look", "Look"], ["search", "Search"], ["talk", "Talk"], ["persuade", "Win over"], ["trick", "Trick"], ["sneak", "Sneak"], ["go", "Go"], ["climb", "Climb"], ["run", "Run"], ["fight", "Fight"], ["guard", "Guard"], ["use", "Use a tool"], ["make", "Make or mend"], ["open", "Open"], ["read", "Read"], ["think", "Work it out"], ["rest", "Rest"], ["heal", "Tend"], ["trade", "Give or trade"], ["steer", "Steer"]];
