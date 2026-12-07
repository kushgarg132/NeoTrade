import React, { useCallback } from 'react';
import Layout from '../components/Layout';
import PageHeader from '../components/ui/PageHeader';
import Activity from '../components/ai/Activity';
import { useLoad } from '../components/ideas/useLoad';
import api, { endpoints } from '../utils/api';
import { useRefetchOn } from '../hooks/useStream';

/** /ai/activity: every autopilot order and refusal; a fill opens its trade. */
const AiActivity = () => {
  const log = useLoad(useCallback(() => api.get(endpoints.settings.autopilotLog).then((r) => r.data), []));
  // Open and closed paper trades: a fill links to whichever it belongs to. A failed fetch just leaves rows unlinked.
  const trades = useLoad(useCallback(() => api.get(endpoints.trades({ venue: 'paper', limit: 500 })).then((r) => r.data), []));
  useRefetchOn(['autopilot'], () => { log.reload(); trades.reload(); });
  const state = { loaded: !log.loading || log.data != null, error: log.error, data: log.data, retry: log.reload };
  return (
    <Layout>
      <PageHeader title="Activity" back="/ai" backLabel="AI" />
      <Activity state={state} trades={trades.data || []} />
    </Layout>
  );
};

export default AiActivity;
