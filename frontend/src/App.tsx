/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import React, { useMemo } from 'react';

import { RouterProvider, createRouter } from '@tanstack/react-router';

import { ThemeProvider as MuiThemeProvider } from '@mui/material/styles';

import { AIProvider } from './contexts/AIContext';
import { ActionProvider } from './contexts/ActionContext';
import { AuthProvider } from './contexts/AuthContext';
import { GlobalProvider } from './contexts/GlobalContext';
import { LinkModalProvider } from './contexts/LinkModalContext';
import { MarketplaceProvider } from './contexts/MarketplaceContext';
import { NotificationProvider } from './contexts/NotificationContext';
import { TaskModalProvider } from './contexts/TaskModalContext';
import { ThemeProvider, useTheme } from './contexts/ThemeContext';
import { TimeFormatProvider } from './contexts/TimeFormatContext';
import { TourProvider } from './contexts/TourContext';
import { UserCacheProvider } from './contexts/UserCacheContext';
import RouteError from './components/errors/RouteError';
import { routeTree } from './routeTree.gen';
import { buildMuiTheme } from './styles/muiTheme';

const router = createRouter({ routeTree, defaultErrorComponent: RouteError });

declare module '@tanstack/react-router' {
  interface Register {
    router: typeof router;
  }
}

// MUI follows the app theme (black / white), so components that are not styled
// by hand get dark surfaces and light text in the dark theme.
function MuiThemeBridge({ children }: { children: React.ReactNode }) {
  const { theme } = useTheme();
  const muiTheme = useMemo(() => buildMuiTheme(theme), [theme]);
  return <MuiThemeProvider theme={muiTheme}>{children}</MuiThemeProvider>;
}

const App: React.FC = () => {
  return (
    <ThemeProvider>
      <MuiThemeBridge>
        <NotificationProvider>
          <AuthProvider>
            <GlobalProvider>
              <TourProvider>
                <MarketplaceProvider>
                  <AIProvider>
                    <ActionProvider>
                      <TaskModalProvider>
                        <LinkModalProvider>
                          <TimeFormatProvider>
                            <UserCacheProvider>
                              <RouterProvider router={router} />
                            </UserCacheProvider>
                          </TimeFormatProvider>
                        </LinkModalProvider>
                      </TaskModalProvider>
                    </ActionProvider>
                  </AIProvider>
                </MarketplaceProvider>
              </TourProvider>
            </GlobalProvider>
          </AuthProvider>
        </NotificationProvider>
      </MuiThemeBridge>
    </ThemeProvider>
  );
};

export default App;
