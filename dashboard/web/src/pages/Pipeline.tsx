import { Boundary } from "../components/Boundary";
import { Boards } from "./pipeline/Boards";
import { Issues } from "./pipeline/Issues";
import { LatestRun } from "./pipeline/LatestRun";
import { Lead } from "./pipeline/Lead";
import { Lifecycle } from "./pipeline/Lifecycle";
import { Quality } from "./pipeline/Quality";
import { RunHistory } from "./pipeline/RunHistory";
import { Stages } from "./pipeline/Stages";
import "./lead.css";
import "./pipeline/pipeline.css";

export function Pipeline() {
  return (
    <>
      {[Lead, LatestRun, Stages, Boards, Quality, Lifecycle, RunHistory, Issues].map(
        (Block, index) => (
          <Boundary key={index}>
            <Block />
          </Boundary>
        ),
      )}
    </>
  );
}
