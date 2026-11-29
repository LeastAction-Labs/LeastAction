/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import React, { createContext, useContext, useEffect, useState } from 'react';

import axios from 'axios';

import OrbitMark from '@/components/ui/OrbitMark';
import { CORE_BACKEND_URL, CORE_FRONTEND_URL } from '@/config/urls';
import {
  type SystemAttributes,
  type UserRecord,
  getSystemAttributes,
} from '@/services/admin.service';
import { setUnauthorizedCallback } from '@/services/api';
import { getMe } from '@/services/user.service';

export interface AuthState {
  isAuthenticated: boolean;
  user: UserRecord | null;
  isAdmin: boolean;
  systemAttributes: SystemAttributes | null;
}

export interface AuthContextType {
  authState: AuthState;
  changeAuthState: (authState: AuthState) => void;
  logout: () => Promise<void>;
  sessionExpired: boolean;
}

const AuthContext = createContext<AuthContextType | undefined>(undefined);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [authState, setAuthState] = useState<AuthState>({
    isAuthenticated: false,
    user: null,
    isAdmin: false,
    systemAttributes: null,
  });

  const [loading, setLoading] = useState(true);
  const [sessionExpired, setSessionExpired] = useState(false);

  const changeAuthState = (newAuthState: AuthState) => setAuthState(newAuthState);

  useEffect(() => {
    setUnauthorizedCallback(() => {
      if (authState.isAuthenticated) setSessionExpired(true);
    });
  }, [authState.isAuthenticated]);

  const logout = async () => {
    await axios.post(`${CORE_BACKEND_URL}/api/v1/logout`, {}, { withCredentials: true });
    localStorage.removeItem('la_state');
    localStorage.removeItem('auth_request_started');
    setAuthState({ isAuthenticated: false, user: null, isAdmin: false, systemAttributes: null });
  };

  useEffect(() => {
    const authRequest = async () => {
      try {
        const user = await getMe();
        setSessionExpired(false);
        try {
          const systemAttributes = await getSystemAttributes();
          setAuthState({
            isAuthenticated: true,
            user: user,
            isAdmin: true,
            systemAttributes,
          });
        } catch {
          setAuthState({
            isAuthenticated: true,
            user: user,
            isAdmin: false,
            systemAttributes: null,
          });
        }
        return;
      } catch {
        if (!localStorage.getItem('auth_request_started')) {
          // to prevent looping ,  once we come to frontend/callback during the whole auth flow
          // at the end of the flow i am removing this key from localstorage
          const redirect_uri = `${CORE_FRONTEND_URL}/public/callback`;
          const state = crypto.randomUUID();
          localStorage.setItem('la_state', state);
          localStorage.setItem('auth_request_started', 'true');
          window.location.replace(
            `${CORE_BACKEND_URL}/api/v1/auth?client_id=frontend&redirect_uri=${redirect_uri}&state=${state}`,
          );
        }
      } finally {
        setLoading(false);
      }
    };
    void authRequest();
  }, []);

  if (loading) {
    return (
      <div
        style={{
          display: 'flex',
          justifyContent: 'center',
          alignItems: 'center',
          height: '100vh',
          backgroundColor: 'var(--bg-primary)',
          color: 'var(--text-secondary)',
        }}
      >
        <OrbitMark size={48} animate />
      </div>
    );
  }

  return (
    <AuthContext.Provider value={{ authState, changeAuthState, logout, sessionExpired }}>
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth() {
  const context = useContext(AuthContext);
  if (context === undefined) {
    throw new Error('useAuth must be used within an AuthProvider');
  }
  return context;
}
