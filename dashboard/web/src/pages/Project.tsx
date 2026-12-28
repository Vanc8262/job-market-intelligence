import { Boundary } from "../components/Boundary";
import { Items } from "./project/Items";
import { Labels } from "./project/Labels";
import { Lead } from "./project/Lead";
import "./lead.css";
import "./project/project.css";

export function Project() {
  return (
    <>
      <Boundary>
        <Lead />
      </Boundary>
      <Boundary>
        <Items />
      </Boundary>
      <Boundary>
        <Labels />
      </Boundary>
    </>
  );
}
