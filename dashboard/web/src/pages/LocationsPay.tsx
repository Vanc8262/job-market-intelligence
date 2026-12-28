import { Boundary } from "../components/Boundary";
import { EmployerPay } from "./locationsPay/EmployerPay";
import { Lead } from "./locationsPay/Lead";
import { Pay } from "./locationsPay/Pay";
import { Places } from "./locationsPay/Places";
import { Workplace } from "./locationsPay/Workplace";
import "./lead.css";
import "./locationsPay/locationsPay.css";

export function LocationsPay() {
  return (
    <>
      <Boundary>
        <Lead />
      </Boundary>
      <Boundary>
        <Workplace />
      </Boundary>
      <Boundary>
        <Places />
      </Boundary>
      <Boundary>
        <Pay />
      </Boundary>
      <Boundary>
        <EmployerPay />
      </Boundary>
    </>
  );
}
