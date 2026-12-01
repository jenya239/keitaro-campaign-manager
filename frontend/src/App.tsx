import { BrowserRouter, Route, Routes } from "react-router-dom";

import { Shell } from "./components/Shell";
import { CampaignList } from "./features/campaigns/CampaignList";
import { CreateCampaign } from "./features/campaigns/CreateCampaign";
import { StreamEditor } from "./features/streams/StreamEditor";

export function App() {
  return (
    <BrowserRouter>
      <Shell>
        <Routes>
          <Route path="/" element={<CampaignList />} />
          <Route path="/campaigns/new" element={<CreateCampaign />} />
          <Route path="/campaigns/:id" element={<StreamEditor />} />
        </Routes>
      </Shell>
    </BrowserRouter>
  );
}
