import { levels, type Level } from "../domain/model";

export function Badge({ level }: { level: Level }) {
  return <span className={"badge b" + levels.indexOf(level)}>{level}</span>;
}
