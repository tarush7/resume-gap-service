const shortDate = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
});

export function dateLabel(date: string) {
  return shortDate.format(new Date(date));
}

export function windowDates(asOf: string, days: number) {
  const end = Date.parse(asOf);
  return Array.from({ length: days }, (_, i) =>
    new Date(end - (days - i - 1) * 86_400_000).toISOString().slice(0, 10),
  );
}
