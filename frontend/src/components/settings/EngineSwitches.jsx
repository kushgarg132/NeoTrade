import React from 'react';
import { Sheet } from './Panel';
import { Row, Toggle } from './Fields';
import useSchedule from '../../hooks/useSchedule';

/**
 * The factor paper book (backend/engine/autorun.py::LONGTERM_PREF). The
 * autopilot's long-term pass runs it too, so while the autopilot is on it
 * shows as kept on.
 */
const EngineSwitches = ({ prefs, save }) => {
  const { t, raw } = useSchedule();
  const autopilot = Boolean(prefs.autopilot_enabled);
  const label = 'Long-term paper book';
  return (
    <Sheet title="Engine" meta={autopilot || prefs.auto_paper_longterm ? 'On' : 'Off'} className="mt-3 sm:mt-4">
      <Row
        label={label}
        hint={`${autopilot ? 'Kept on while the autopilot is on. ' : ''}Runs the factor portfolio on paper with its own ₹3 lakh book: the top Nifty 200 stocks by momentum and low volatility, rebalanced at ${t.morning} on the first trading day of each month, in a liquid ETF whenever the Nifty is below its 200-day average. Stop and target checks run every ${raw.exit_check_minutes} minutes in session, and a Telegram digest follows.`}
      >
        {autopilot
          ? <Toggle on label={`${label}: kept on by the autopilot`} disabled />
          : <Toggle on={prefs.auto_paper_longterm} label={label} onClick={() => save({ auto_paper_longterm: !prefs.auto_paper_longterm })} />}
      </Row>
    </Sheet>
  );
};

export default EngineSwitches;
