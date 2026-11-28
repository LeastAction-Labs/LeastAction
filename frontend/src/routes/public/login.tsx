/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { createFileRoute} from "@tanstack/react-router";
import { useEffect, useState } from "react";
import {
  Box,
  TextField,
  Button,
  Typography,
  Paper,
  Container,
  InputAdornment,
  IconButton,
  Alert,
  FormControl,
  FormLabel,
  FormControlLabel,
  RadioGroup,
  Radio,
} from "@mui/material";
import { Visibility, VisibilityOff, Person, Lock } from "@mui/icons-material";
import { CORE_BACKEND_URL, CORE_FRONTEND_URL } from "@/config/urls";
import axios from "axios";

export const Route = createFileRoute("/public/login")({
  component: LoginComponent,
  validateSearch: (search: Record<string, unknown>) => {
    return {
      redirect:
        typeof search.redirect === "string" ? search.redirect : undefined,
    };
  },
});

function LoginComponent() {
  const [formData, setFormData] = useState({
    username: "",
    password: "",
  });
  const [showPassword, setShowPassword] = useState(false);
  // Whether this instance accepts self-signup at all. It is off by default and off
  // whenever SSO is on (the identity provider owns registration there), so the link
  // is drawn from the instance's answer rather than assumed — offering a button that
  // 400s is worse than not offering one.
  const [signupEnabled, setSignupEnabled] = useState(false);
  const [ssoEnabled, setSsoEnabled] = useState(false);

  useEffect(() => {
    // /auth/config needs no session on purpose: the client that has to know what to
    // draw is precisely the one that has not signed in yet.
    void axios
      .get<{ signup_enabled?: boolean, sso_enabled?: boolean }>(`${CORE_BACKEND_URL}/api/v1/auth/config`)
      .then(({ data }) => {
        setSignupEnabled(Boolean(data?.signup_enabled));
        setSsoEnabled(Boolean(data?.sso_enabled));
      })
      .catch(() => setSignupEnabled(false));
  }, []);
  const [viewMode, setViewMode] = useState<'developer' | 'business' | 'agent'>(() => {
    const m = localStorage.getItem('la_view_mode');
    return m === 'business' || m === 'agent' ? m : 'developer';
  });
  const [_logoutLoading,setLogoutLoading] = useState(false);
  const [loginError, setLoginError] = useState("");
  const [errors, setErrors] = useState({
    username: "",
    password: "",
  });

  const handleInputChange =
    (field: string) => (event: React.ChangeEvent<HTMLInputElement>) => {
      setFormData((prev) => ({
        ...prev,
        [field]: event.target.value,
      }));
      // Clear errors when user starts typing
      if (loginError) setLoginError("");
      if (errors[field as keyof typeof errors]) {
        setErrors((prev) => ({
          ...prev,
          [field]: "",
        }));
      }
    };

  const handleTogglePasswordVisibility = () => {
    setShowPassword((prev) => !prev);
  };

  const validateForm = () => {
    const newErrors = {
      username: "",
      password: "",
    };

    if (!formData.username.trim()) {
      newErrors.username = "Username is required";
    }

    if (!formData.password) {
      newErrors.password = "Password is required";
    } else if (formData.password.length < 6) {
      newErrors.password = "Password must be at least 6 characters";
    }

    setErrors(newErrors);
    return !newErrors.username && !newErrors.password;
  };

  const logout = async () => {
    setLogoutLoading(true)
    await axios.post(`${CORE_BACKEND_URL}/api/v1/logout`,{},{withCredentials:true})
    localStorage.removeItem("la_state");
    localStorage.removeItem("auth_request_started");
    setLogoutLoading(false)
    window.location.reload()
  };

  const handleSSOLogin = () => {
    localStorage.setItem('la_view_mode', viewMode);
    const redirect_uri = `${CORE_FRONTEND_URL}/public/callback`;
    const state = crypto.randomUUID();
    localStorage.setItem('la_state', state);
    localStorage.setItem('auth_request_started', 'true');
    window.location.replace(
      `${CORE_BACKEND_URL}/api/v1/auth?client_id=frontend&redirect_uri=${redirect_uri}&state=${state}&login_source=sso`,
    );
  };

  const handleSubmit = (event?: React.FormEvent) => {
    event?.preventDefault();
    if (!validateForm()) return;

    localStorage.setItem('la_view_mode', viewMode);

    setLoginError("");

    const username = formData.username;
    const password = formData.password;
    const loginUrl = `${CORE_BACKEND_URL}/api/v1/login?username=${username}`;

    const form = document.createElement('form');
    form.method = 'POST';
    form.action = loginUrl;

    const userField = document.createElement('input');
    userField.type = 'hidden';
    userField.name = 'username';
    userField.value = username;
    form.appendChild(userField);

    const passField = document.createElement('input');
    passField.type = 'hidden';
    passField.name = 'password';
    passField.value = password;
    form.appendChild(passField);

    document.body.appendChild(form);
    form.submit();

  };

  return (

    <Container component="main" maxWidth="sm">
      <Box
        sx={{
          minHeight: "100vh",
          display: "flex",
          flexDirection: "column",
          justifyContent: "center",
          alignItems: "center",
        }}
      >
        <Paper
          elevation={3}
          sx={{
            padding: 4,
            display: "flex",
            flexDirection: "column",
            alignItems: "center",
            width: "100%",
            maxWidth: 400,
          }}
        >
          <Typography
            component="h1"
            variant="h4"
            sx={{ mb: 3, fontWeight: "bold" }}
          >
            Sign In
          </Typography>

          <Box sx={{ width: "100%" }}>
            {loginError && (
              <Alert severity="error" sx={{ mb: 2 }}>
                {loginError}
              </Alert>
            )}

            <TextField
              margin="normal"
              required
              fullWidth
              id="username"
              label="Username"
              name="username"
              autoComplete="username"
              autoFocus
              value={formData.username}
              onChange={handleInputChange("username")}
              error={!!errors.username}
              helperText={errors.username}
              InputProps={{
                startAdornment: (
                  <InputAdornment position="start">
                    <Person />
                  </InputAdornment>
                ),
              }}
            />

            <TextField
              margin="normal"
              required
              fullWidth
              name="password"
              label="Password"
              type={showPassword ? "text" : "password"}
              id="password"
              autoComplete="current-password"
              value={formData.password}
              onChange={handleInputChange("password")}
              error={!!errors.password}
              helperText={errors.password}
              InputProps={{
                startAdornment: (
                  <InputAdornment position="start">
                    <Lock />
                  </InputAdornment>
                ),
                endAdornment: (
                  <InputAdornment position="end">
                    <IconButton
                      aria-label="toggle password visibility"
                      onClick={handleTogglePasswordVisibility}
                      edge="end"
                    >
                      {showPassword ? <VisibilityOff /> : <Visibility />}
                    </IconButton>
                  </InputAdornment>
                ),
              }}
            />

            <FormControl sx={{ mt: 1.5, mb: 0.5 }}>
              <FormLabel sx={{ fontSize: '0.8rem', fontWeight: 600, mb: 0.5 }}>
                After sign-in, open
              </FormLabel>
              <RadioGroup
                value={viewMode}
                onChange={(e) => setViewMode(e.target.value as 'developer' | 'business' | 'agent')}
              >
                <FormControlLabel
                  value="developer"
                  control={<Radio size="small" sx={{ pt: 0.25 }} />}
                  label={
                    <Box>
                      <Typography variant="body2" sx={{ fontWeight: 500 }}>Developer View</Typography>
                      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                        Full catalog, pipelines and code
                      </Typography>
                    </Box>
                  }
                  sx={{ alignItems: 'flex-start' }}
                />
                <FormControlLabel
                  value="business"
                  control={<Radio size="small" sx={{ pt: 0.25 }} />}
                  label={
                    <Box>
                      <Typography variant="body2" sx={{ fontWeight: 500 }}>Explorer View</Typography>
                      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                        Clean report explorer for non-technical users
                      </Typography>
                    </Box>
                  }
                  sx={{ alignItems: 'flex-start' }}
                />
                <FormControlLabel
                  value="agent"
                  control={<Radio size="small" sx={{ pt: 0.25 }} />}
                  label={
                    <Box>
                      <Typography variant="body2" sx={{ fontWeight: 500 }}>Agent View</Typography>
                      <Typography variant="caption" sx={{ color: 'text.secondary' }}>
                        Agent inbox, documents and chat
                      </Typography>
                    </Box>
                  }
                  sx={{ alignItems: 'flex-start' }}
                />
              </RadioGroup>
            </FormControl>

            <Button
              type="submit"
              fullWidth
              variant="contained"
              onClick={() => void handleSubmit()}
              sx={{ mt: 3, mb: 2, py: 1.5, fontSize: "1.1rem" }}
            >
              Sign In
            </Button>

            {ssoEnabled && (
              <Button
                type="submit"
                fullWidth
                variant="contained"
                onClick={() => void handleSSOLogin()}
                sx={{ mt: 3, mb: 2, py: 1.5, fontSize: "1.1rem" }}
              >
                Login using SSO
              </Button>
            )}

            <Button
              type="submit"
              fullWidth
              variant="contained"
              onClick={() => void logout()}
              sx={{ mt: 3, mb: 2, py: 1.5, fontSize: "1.1rem" }}
            >
              Clear Site Data
            </Button>

            {signupEnabled && (
              <Box sx={{ textAlign: "center", mt: 2 }}>
                <Typography variant="body2">
                  Don&apos;t have an account?{" "}
                  <Button
                    href="/public/register"
                    variant="text"
                    sx={{ textTransform: "none", fontWeight: "bold" }}
                  >
                    Sign Up
                  </Button>
                </Typography>
              </Box>
            )}
          </Box>
        </Paper>
      </Box>
    </Container>
  );
}
