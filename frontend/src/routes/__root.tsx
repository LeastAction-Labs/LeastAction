/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { Navigate, Outlet, createRootRoute, useRouterState } from '@tanstack/react-router';

import Backdrop from '@mui/material/Backdrop';
import Box from '@mui/material/Box';
import Button from '@mui/material/Button';
import Paper from '@mui/material/Paper';
import Typography from '@mui/material/Typography';

import ChatbotWidget from '../components/chatbot/ChatbotWidget';
import NotFound from '../components/errors/NotFound';
import TourPanel from '../components/tour/TourPanel';
import OrbitMark from '../components/ui/OrbitMark';
import { useAuth } from '../contexts/AuthContext';
import { ChatDockProvider, useChatDock } from '../contexts/ChatDockContext';
import { useTimeFormat } from '../contexts/TimeFormatContext';

// import SessionLogButton from "../components/SessionLogButton";

function RootComponent() {
  const { authState, sessionExpired, logout } = useAuth();
  const pathname = useRouterState({ select: (s) => s.location.pathname });
  const { timeZone } = useTimeFormat();

  if (!authState.isAuthenticated && !location.pathname.startsWith('/public')) {
    return <Navigate to="/public/login" search={{ redirect: location.href }} />;
  }

  const goToLogin = () => {
    void logout();
    window.location.href = '/public/login';
  };

  return (
    <ChatDockProvider>
      <AppShell timeZone={timeZone} pathname={pathname} />
      {sessionExpired && !pathname.startsWith('/public') && (
        <Backdrop
          open
          onClick={goToLogin}
          sx={{ zIndex: 9999, backgroundColor: 'rgba(0,0,0,0.75)' }}
        >
          <Paper
            onClick={(e) => e.stopPropagation()}
            sx={{
              p: 4,
              textAlign: 'center',
              maxWidth: 360,
              width: '100%',
              borderRadius: 2,
              backgroundColor: 'var(--bg-primary)',
              color: 'var(--text-primary)',
            }}
          >
            <Box
              sx={{
                display: 'flex',
                justifyContent: 'center',
                color: 'var(--text-secondary)',
                mb: 1.5,
              }}
            >
              <OrbitMark size={48} />
            </Box>
            <Typography
              sx={{ fontSize: '1.05rem', fontWeight: 600, mb: 0.5, color: 'var(--text-primary)' }}
            >
              Session expired
            </Typography>
            <Typography sx={{ fontSize: '0.875rem', mb: 0.5, color: 'var(--text-secondary)' }}>
              Sign in again to continue.
            </Typography>
            <Typography
              sx={{ fontSize: '0.78rem', fontStyle: 'italic', mb: 3, color: 'var(--text-dim)' }}
            >
              Your session reached its half-life.
            </Typography>
            <Button variant="contained" onClick={goToLogin} fullWidth>
              Sign in
            </Button>
          </Paper>
        </Backdrop>
      )}
    </ChatDockProvider>
  );
}

// Renders the main app content and the chatbot. Lives inside ChatDockProvider so
// it can reserve right-edge space when the chat is docked, shrinking the content
// beside the docked panel instead of letting it overlap.
function AppShell({ timeZone, pathname }: { timeZone: string; pathname: string }) {
  const { reservedRight } = useChatDock();
  let hideChatbotWidget = false;
  if (pathname.startsWith('/agents') || pathname.startsWith('/public')) hideChatbotWidget = true;
  return (
    <div
      key={timeZone}
      className="min-h-screen relative overflow-hidden"
      style={{
        backgroundColor: 'var(--bg-primary)',
        color: 'var(--text-primary)',
        paddingRight: reservedRight,
        transition: 'padding-right 0.2s ease',
      }}
    >
      <main className="w-full relative z-10">
        <Outlet />
      </main>
      {/* <SessionLogButton /> */}
      {pathname !== '/explore' && !pathname.startsWith('/agents') && <TourPanel />}
      {!hideChatbotWidget && <ChatbotWidget />}
    </div>
  );
}

export const Route = createRootRoute({
  notFoundComponent: NotFound,
  component: RootComponent,
});
