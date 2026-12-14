import { Navigate, Route, Routes } from "react-router-dom";

import LandingPage from "../modules/home/LandingPage";
import WishlistPage from "../modules/home/WishlistPage";

import LoginPage from "../modules/auth/LoginPage";
import RegisterPage from "../modules/auth/RegisterPage";
import UnauthorizedPage from "../common/components/UnauthorisedPage";

import DonorDashboard from "../modules/donors/DonorDashboard";
import DonationPage from "../modules/donors/DonationPage";
import FurnitureDetail from "../modules/donors/FurnitureDetail";
import CancelView from "../modules/donors/CancelView";

import SocialWorkerDashboard from "../modules/socialWorkers/SocialWorkerDashboard";
import CaseForm from "../modules/socialWorkers/CaseForm";

import FurnitureList from "../modules/furniture/FurnitureList";
import FurnitureForm from "../modules/furniture/FurnitureForm";
import FurnitureDetailsPage from "../modules/furniture/FurnitureDetailsPage";

import MatchList from "../modules/matching/MatchList";

import AdminDashboard from "../modules/admin/AdminDashboard";
import HelpPage from "../modules/help/HelpPage";
import ProfilePage from "../modules/profile/ProfilePage";
import ThanksPage from "../modules/thanks/ThanksPage";

import ProtectedRoute from "./ProtectedRoute";

export function AppRouter() {
  return (
    <Routes>
      {/* Default */}
      <Route
        path="/"
        element={<LandingPage />}
      />

      {/* Public */}
      <Route
        path="/login"
        element={<LoginPage />}
      />

      <Route
        path="/register"
        element={<RegisterPage />}
      />

      <Route
        path="/unauthorized"
        element={<UnauthorizedPage />}
      />

      <Route
        path="/furniture"
        element={<FurnitureList />}
      />

      <Route
        path="/wishlist"
        element={<WishlistPage />}
      />

      {/* Donor */}
      <Route
        path="/donor"
        element={
          <ProtectedRoute roles={["donor", "admin"]}>
            <DonorDashboard />
          </ProtectedRoute>
        }
      />

      <Route
        path="/donor/furniture/:id"
        element={
          <ProtectedRoute roles={["donor", "admin"]}>
            <FurnitureDetail />
          </ProtectedRoute>
        }
      />

      <Route
        path="/donor/furniture/:id/cancel"
        element={
          <ProtectedRoute roles={["donor"]}>
            <CancelView />
          </ProtectedRoute>
        }
      />

      <Route
        path="/donor/furniture/:id/edit"
        element={
          <ProtectedRoute roles={["donor", "admin"]}>
            {/* PRD EPIC 2: edit in the full donor form (FurnitureForm edit mode). */}
            <FurnitureForm />
          </ProtectedRoute>
        }
      />

      <Route
        path="/donate"
        element={
          <ProtectedRoute roles={["donor", "admin"]}>
            <DonationPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/furniture/new"
        element={
          <ProtectedRoute roles={["donor", "admin"]}>
            <FurnitureForm />
          </ProtectedRoute>
        }
      />

      {/* Social worker */}
      <Route
        path="/workspace"
        element={
          <ProtectedRoute
            roles={["social_worker", "admin"]}
            requireApproval
          >
            <SocialWorkerDashboard />
          </ProtectedRoute>
        }
      />

      <Route
        path="/cases/new"
        element={
          <ProtectedRoute
            roles={["social_worker", "admin"]}
            requireApproval
          >
            <CaseForm />
          </ProtectedRoute>
        }
      />

      <Route
        path="/matches"
        element={
          <ProtectedRoute
            roles={["social_worker", "admin"]}
            requireApproval
          >
            <MatchList />
          </ProtectedRoute>
        }
      />

      <Route
        path="/furniture/:id"
        element={<FurnitureDetailsPage />}
      />

      <Route path="/help" element={<HelpPage />} />

      <Route
        path="/thanks"
        element={
          <ProtectedRoute roles={["donor", "admin"]}>
            <ThanksPage />
          </ProtectedRoute>
        }
      />

      <Route
        path="/profile"
        element={
          <ProtectedRoute roles={["donor", "social_worker", "admin"]}>
            <ProfilePage />
          </ProtectedRoute>
        }
      />

      {/* Admin */}
      <Route
        path="/admin"
        element={
          <ProtectedRoute roles={["admin"]}>
            <AdminDashboard />
          </ProtectedRoute>
        }
      />

      {/* Catch-all */}
      <Route
        path="*"
        element={<Navigate to="/" replace />}
      />
    </Routes>
  );
}