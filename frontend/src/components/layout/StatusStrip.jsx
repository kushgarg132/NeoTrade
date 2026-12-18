import React from 'react';
import { Link } from 'react-router-dom';
import api, { endpoints } from '../../utils/api';

/** An expired-login alert goes straight to that broker's login, in this tab: iOS blocks a pop-up opened
 * after an await, and the broker's redirect lands on Settings -> Accounts, which finishes the connect.
 * If the URL cannot be built, the link's own target (Accounts) still opens. */
const openBrokerLogin = (e, a) => {
  e.preventDefault();
  api.get(endpoints.broker.loginUrl(a.login))
    .then((res) => window.location.assign(res.data.url))
    .catch(() => window.location.assign(a.to));
};

const tint = (danger) => ({ background: `color-mix(in oklab, var(${danger ? '--loss' : '--warn'}) 14%, var(--surface))` });
const focus = 'focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-[var(--accent)]';

/**
 * The shell's danger line, on every page under the header (PRODUCT.md: live armed and the kill switch must
 * never be inferable only from one page). `items` is utils/home.js::alerts, most severe first; nothing renders
 * when it is empty. The kill switch is the one red strip; live armed is amber. Expired logins share one amber
 * strip with a "Log in" link per broker, so two expired logins cost one row, not two.
 */
const StatusStrip = ({ items }) => {
  const logins = items.filter((a) => a.login);
  const rest = items.filter((a) => !a.login);
  if (!items.length) return false;
  return (
    <div className="max-w-[1120px] px-4 lg:px-8 pt-3 space-y-2">
      {rest.map((a) => (
        <Link key={a.id} to={a.to} role="alert" style={tint(a.danger)}
              className={`tap toast-in flex items-center justify-between gap-3 min-h-11 rounded-[12px] px-3 py-2 text-[14px] font-medium ${a.danger ? 'text-[var(--loss)]' : 'text-[var(--warn)]'} ${focus}`}>
          <span>{a.text}</span>
          <span className="shrink-0 font-semibold underline">{a.action}</span>
        </Link>
      ))}
      {logins.length > 0 && (
        <div role="alert" style={tint(false)}
             className="toast-in flex flex-wrap items-center gap-x-3 gap-y-1 min-h-11 rounded-[12px] pl-3 pr-1 py-1 text-[14px] font-medium text-[var(--warn)]">
          <span className="mr-auto">{logins.length > 1 ? 'Broker logins expired' : logins[0].text}</span>
          {logins.map((a) => (
            <Link key={a.id} to={a.to} onClick={(e) => openBrokerLogin(e, a)}
                  aria-label={`${a.text}: log in`}
                  className={`tap inline-flex items-center min-h-11 px-2 rounded-[8px] font-semibold underline underline-offset-2 ${focus}`}>
              {logins.length > 1 ? a.name : a.action}
            </Link>
          ))}
        </div>
      )}
    </div>
  );
};

export default StatusStrip;
