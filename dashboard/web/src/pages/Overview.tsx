import { Boundary } from "../components/Boundary";
import { Figures } from "./overview/Figures";
import { HowMade } from "./overview/HowMade";
import { Lead } from "./overview/Lead";
import { RoleFamilies } from "./overview/RoleFamilies";
import { Roadmap } from "./overview/Roadmap";
import { SkillsByFamily } from "./overview/SkillsByFamily";
import { WherePay } from "./overview/WherePay";
import "./lead.css";
import "./overview/overview.css";

export function Overview() {
  return (
    <>
      <Boundary>
        <Lead />
      </Boundary>
      <Boundary>
        <Figures />
      </Boundary>
      <Boundary>
        <SkillsByFamily />
      </Boundary>
      <div className="cols overview-cols">
        <Boundary>
          <RoleFamilies />
        </Boundary>
        <Boundary>
          <WherePay />
        </Boundary>
        <Boundary>
          <HowMade />
        </Boundary>
      </div>
      <Boundary>
        <Roadmap />
      </Boundary>
    </>
  );
}
