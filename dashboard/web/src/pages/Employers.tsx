import { Boundary } from "../components/Boundary";
import { EmployerTable } from "./employers/EmployerTable";
import { Lead } from "./employers/Lead";
import "./lead.css";

export function Employers() {
  return (
    <>
      <Boundary>
        <Lead />
      </Boundary>
      <Boundary>
        <EmployerTable />
      </Boundary>
    </>
  );
}
