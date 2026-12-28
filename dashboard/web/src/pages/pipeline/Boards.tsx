import { count } from "../../format";
import type { Pipeline } from "../../snapshot";
import { PipelineSection } from "./PipelineSection";
import { BOARD_STATES, boardsTitle, boardTotals, stateText } from "./sentences";

function Counts({ counts }: { counts: Record<string, number> }) {
  return (
    <table className="plain">
      <caption>Boards by state</caption>
      <thead>
        <tr>
          <th scope="col">State</th>
          <th scope="col">Boards</th>
          <th scope="col">What it means</th>
        </tr>
      </thead>
      <tbody>
        {BOARD_STATES.map(({ state, text, meaning }) => (
          <tr key={state}>
            <th scope="row">{text}</th>
            {/* A state the export left out is a dash, not zero. */}
            <td className="num">{count(counts[state])}</td>
            <td>{meaning}</td>
          </tr>
        ))}
      </tbody>
    </table>
  );
}

function Watch({ run }: { run: Pipeline }) {
  const boards = run.boards_to_watch;
  const unnamed = boardTotals(run.board_counts).other - boards.length;
  return (
    <div className="watch">
      {boards.length > 0 ? (
        <table className="plain">
          <caption>Boards to watch</caption>
          <thead>
            <tr>
              <th scope="col">Board</th>
              <th scope="col">State</th>
            </tr>
          </thead>
          <tbody>
            {boards.map((board) => (
              <tr key={`${board.target} ${board.state}`}>
                <th scope="row" className="num">
                  {board.target}
                </th>
                <td>{stateText(board.state)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      ) : (
        <p>No board is listed to watch.</p>
      )}
      {unnamed > 0 && <p className="note">Counted as not OK but not listed: {count(unnamed)}.</p>}
      <p className="note">
        A name written as watchlist# and a code stands for a private employer&apos;s board; private
        employers are never named.
      </p>
    </div>
  );
}

export function Boards() {
  return (
    <PipelineSection
      label="Boards"
      question="Are the boards still collecting?"
      title={(run) => boardsTitle(run.board_counts)}
    >
      {(run) => (
        <>
          <p className="note">
            Counts include watchlist boards and boards collected on the laptop, so they need not
            match the number attempted in the latest run.
          </p>
          <div className="cols board-cols">
            <Counts counts={run.board_counts} />
            <Watch run={run} />
          </div>
        </>
      )}
    </PipelineSection>
  );
}
