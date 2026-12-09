import { Tab, Tabs } from '@mui/material';
import { useState } from 'react';
import AiObservabilityPage from '../ai-observability/AiObservabilityPage';
import CorporateActionsPage from '../corporate-actions/CorporateActionsPage';
import NewTransactionsPage from '../new-transactions/NewTransactionsPage';
import ReviewQueuePage from './ReviewQueuePage';

const PANELS = [
  ['Review Queue', ReviewQueuePage], ['Corporate Actions', CorporateActionsPage],
  ['New Transaction Proposals', NewTransactionsPage],
  ['AI Investigation', AiObservabilityPage],
] as const;

export default function ReviewWorkspacePage() {
  const [tab, setTab] = useState(0);
  const Panel = PANELS[tab][1];
  return <>
    <Tabs value={tab} onChange={(_, value) => setTab(value)} variant="scrollable" scrollButtons="auto"
      sx={{ mb: 2, borderBottom: 1, borderColor: 'divider' }}>
      {PANELS.map(([name]) => <Tab key={name} label={name} />)}
    </Tabs>
    <Panel />
  </>;
}
