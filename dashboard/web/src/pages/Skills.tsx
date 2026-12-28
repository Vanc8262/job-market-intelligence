import { Boundary } from "../components/Boundary";
import { ByFamily } from "./skills/ByFamily";
import { Categories } from "./skills/Categories";
import { HeatAll } from "./skills/HeatAll";
import { Lead } from "./skills/Lead";
import { ModelNote } from "./skills/ModelNote";
import { TopSkills } from "./skills/TopSkills";
import "./lead.css";
import "./skills/skills.css";

export function Skills() {
  return (
    <>
      <Boundary>
        <Lead />
      </Boundary>
      <Boundary>
        <TopSkills />
      </Boundary>
      <Boundary>
        <ByFamily />
      </Boundary>
      <Boundary>
        <HeatAll />
      </Boundary>
      <Boundary>
        <Categories />
      </Boundary>
      <Boundary>
        <ModelNote />
      </Boundary>
    </>
  );
}
