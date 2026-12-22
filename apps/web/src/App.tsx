import {
  Route,
  createBrowserRouter,
  createRoutesFromElements,
  RouterProvider,
} from "react-router-dom";
import MainLayout from "./layouts/MainLayout";
import FilterPage from "./pages/FilterPage";
import NotFoundPage from "./pages/NotFoundPage";
import SignInPage from "./pages/SignInPage";
import ProfessorDashboard from "./pages/ProfessorDashboard";
import ProfessorProfile from "./pages/ProfessorProfile";
import ProfileRoute from "./pages/ProfileRoute";

import InfoPage from "./pages/InfoPage";
import { useEffectiveSession } from "./lib/useEffectiveSession";

const router = createBrowserRouter(
  createRoutesFromElements(
    <Route path="/" element={<MainLayout />}>
      <Route index element={<FilterPage />} />
      <Route path="/dashboard" element={<ProfileRoute />} />
      <Route path="/profile" element={<ProfileRoute />} />
      <Route path="/professor-dashboard" element={<ProfessorDashboard />} />
      <Route path="/professor/:andrewId" element={<ProfessorProfile />} />
      <Route path="/info/:id" element={<InfoPage />} />
      <Route path="*" element={<NotFoundPage />} />
    </Route>
  )
);

const App = () => {
  // The mock session stands in when signed out under mock mode (VITE_DEV_BYPASS_AUTH);
  // otherwise, and always in production builds, this is the real session.
  const { data: session, isPending } = useEffectiveSession();

  if (isPending) return null;

  return session ? <RouterProvider router={router} /> : <SignInPage />;
};

export default App;
