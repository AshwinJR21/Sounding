// Line icons, drawn here so that nothing is loaded from outside.

const PATHS = {
  check: "M5 12.5l4.5 4.5L19 7.5",
  clock: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM12 8v4.5l3 1.5",
  snowflake: "M12 3v18M4.2 7.5l15.6 9M19.8 7.5l-15.6 9",
  silent: "M12 4a8 8 0 1 0 0 16 8 8 0 0 0 0-16zM6.4 6.4l11.2 11.2",
  question: "M8.5 9a3.5 3.5 0 1 1 5 3.2c-1 .5-1.5 1.1-1.5 2.3M12 18.5v.1",
  pin: "M12 21s7-6.2 7-11.5a7 7 0 0 0-14 0C5 14.8 12 21 12 21zM12 7a2.5 2.5 0 1 0 0 5 2.5 2.5 0 0 0 0-5z",
  battery: "M3 8h15v8H3zM21 11v2M6.5 11v2M10 11v2",
  motion: "M2 12h4l2.5-6 4 12 3-9 1.5 3h5",
  boat: "M3 15h18l-2.5 4.5h-13zM11 15V4l7 8h-7",
  shore: "M12 10v10M8 20h8M8.5 5a5 5 0 0 0 0 7M15.5 5a5 5 0 0 1 0 7M12 8.5v.1",
  bolt: "M13 3L5 14h6l-1 7 8-11h-6z",
  close: "M6 6l12 12M18 6L6 18",
  sun: "M12 8a4 4 0 1 0 0 8 4 4 0 0 0 0-8zM12 2v2.5M12 19.5V22M2 12h2.5M19.5 12H22M5 5l1.7 1.7M17.3 17.3L19 19M19 5l-1.7 1.7M6.7 17.3L5 19",
  moon: "M20 14.5A8 8 0 1 1 9.5 4 6.5 6.5 0 0 0 20 14.5z",
  sounding: "M12 2v11M12 13l-2.5 5.5a2.7 2.7 0 0 0 5 0zM3 7q2.25-2 4.5 0t4.5 0 4.5 0 4.5 0",
};

export type IconName = keyof typeof PATHS;

export function Icon({ name }: { name: IconName }) {
  return (
    <svg className="icon" viewBox="0 0 24 24" aria-hidden="true">
      <path d={PATHS[name]} />
    </svg>
  );
}
