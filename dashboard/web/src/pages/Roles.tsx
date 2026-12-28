import { Boundary } from "../components/Boundary";
import { Families } from "./roles/Families";
import { Lead } from "./roles/Lead";
import { Seniority } from "./roles/Seniority";
import { Titles } from "./roles/Titles";
import "./lead.css";

export function Roles() {
  return (
    <>
      <Boundary>
        <Lead />
      </Boundary>
      <Boundary>
        <Families />
      </Boundary>
      <Boundary>
        <Seniority />
      </Boundary>
      <Boundary>
        <Titles />
      </Boundary>
    </>
  );
}
