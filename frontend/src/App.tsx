import { Route, Routes } from "react-router-dom";
import Layout from "./components/Layout";
import ConnectionDetail from "./pages/ConnectionDetail";
import Connections from "./pages/Connections";
import Dashboard from "./pages/Dashboard";
import Resources from "./pages/Resources";
import Schemas from "./pages/Schemas";
import Settings from "./pages/Settings";

export default function App() {
  return (
    <Layout>
      <Routes>
        <Route path="/" element={<Dashboard />} />
        <Route path="/connections" element={<Connections />} />
        <Route path="/connections/:id" element={<ConnectionDetail />} />
        <Route path="/schemas" element={<Schemas />} />
        <Route path="/resources" element={<Resources />} />
        <Route path="/settings" element={<Settings />} />
      </Routes>
    </Layout>
  );
}
