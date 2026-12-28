import { dateTime, longDate } from "../../format";
import { ROUTES } from "../../routes";
import { useSnapshot } from "../../snapshotContext";
import { headerStatus } from "../../status";
import { statusTitle } from "./sentences";

const QUESTION = ROUTES[5].question;

export function Lead({ now = new Date() }: { now?: Date }) {
  const snapshot = useSnapshot();
  return (
    <section className="lead">
      <p className="label">Pipeline · {longDate(snapshot.gold_generated_at)}</p>
      <h1>{snapshot.pipeline ? statusTitle(headerStatus(snapshot, now)) : QUESTION}</h1>
      <p className="lead-basis">
        Data as of {dateTime(snapshot.gold_generated_at)}; snapshot built{" "}
        {dateTime(snapshot.built_at)}.
      </p>
    </section>
  );
}
