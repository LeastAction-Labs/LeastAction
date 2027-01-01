import { useCallback, useEffect, useState } from 'react';

import DeleteIcon from '@mui/icons-material/Delete';
import {
  Autocomplete,
  Box,
  Button,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  IconButton,
  Paper,
  Table,
  TableBody,
  TableCell,
  TableContainer,
  TableHead,
  TableRow,
  TextField,
  Typography,
} from '@mui/material';

import { createCatalogItem, searchCatalogItems } from '@/services';
import { searchUsers } from '@/services/user.service';

// Replace or import these API helper functions according to your codebase

interface ConnectionConfigDialogProps {
  open: boolean;
  onClose: () => void;
  teamLaui: string;
  connectionSubtype: string; // e.g. "jira", "confluence"
}

export default function ConnectionConfigDialog({
  open,
  onClose,
  teamLaui,
  connectionSubtype,
}: ConnectionConfigDialogProps) {
  // Loading & Error states
  const [loading, setLoading] = useState<boolean>(false);
  const [saving, setSaving] = useState<boolean>(false);

  // Data states
  const [docWikiFolder, setDocWikiFolder] = useState<any>(null);
  const [usersList, setUsersList] = useState<any[]>([]);

  // Track configurations (original from backend vs local modifications)
  const [originalConfig, setOriginalConfig] = useState<Record<string, any>>({});
  const [currentConfig, setCurrentConfig] = useState<Record<string, any>>({});

  const connectorLabel = connectionSubtype
    ? connectionSubtype.charAt(0).toUpperCase() + connectionSubtype.slice(1)
    : 'Connector';

  // 1. Fetch data on dialog open
  const loadDialogData = useCallback(async () => {
    if (!open || !connectionSubtype) return;

    setLoading(true);
    try {
      // Fetch matching doc_wiki folder
      const catalogResponse = await searchCatalogItems('folder.doc_wiki', false, {
        filters: { name: connectorLabel },
        projection: ['*'],
      });
      const folder = catalogResponse?.items?.[0] || null;
      setDocWikiFolder(folder);

      // Extract existing config
      const fetchedConfig = folder?.folder_metadata?.users || {};
      setOriginalConfig(fetchedConfig);
      setCurrentConfig(structuredClone(fetchedConfig));

      // Fetch user directory
      const usersResponse = await searchUsers({});
      setUsersList(usersResponse?.users || []);
    } catch (error) {
      console.error('Failed to initialize connection configuration dialog:', error);
    } finally {
      setLoading(false);
    }
  }, [open, connectionSubtype, connectorLabel, teamLaui]);

  useEffect(() => {
    if (open) {
      void loadDialogData();
    }
  }, [open, loadDialogData]);

  // 2. Handlers for local edits
  const handleUserChange = (connectorId: string, selectedUser: any) => {
    setCurrentConfig((prev) => ({
      ...prev,
      [connectorId]: {
        ...prev[connectorId],
        user_laui: selectedUser ? selectedUser.laui : null,
      },
    }));
  };

  const handleRemoveUser = (connectorId: string) => {
    setCurrentConfig((prev) => ({
      ...prev,
      [connectorId]: {
        ...prev[connectorId],
        user_laui: null,
      },
    }));
  };

  // 3. Save logic with space patch calculation
  const handleSave = async () => {
    if (!docWikiFolder) return;

    setSaving(true);
    try {
      // Find modified entries where user_laui changed
      const changedEntries: Array<{
        connectorId: string;
        oldLaui?: string;
        newLaui?: string;
        spaces: string[];
      }> = [];

      for (const connectorId of Object.keys(currentConfig)) {
        const oldVal = originalConfig[connectorId] || {};
        const newVal = currentConfig[connectorId] || {};

        const oldLaui = oldVal.user_laui;
        const newLaui = newVal.user_laui;

        if (oldLaui !== newLaui) {
          changedEntries.push({
            connectorId,
            oldLaui,
            newLaui,
            spaces: newVal.spaces || oldVal.spaces || [],
          });
        }
      }

      // Group access modifications by space ID
      const spacePatches: Record<string, { addEditors: Set<string>; removeEditors: Set<string> }> =
        {};

      for (const entry of changedEntries) {
        for (const spaceId of entry.spaces) {
          if (!spacePatches[spaceId]) {
            spacePatches[spaceId] = {
              addEditors: new Set(),
              removeEditors: new Set(),
            };
          }

          if (entry.newLaui) {
            spacePatches[spaceId].addEditors.add(entry.newLaui);
          }
          if (entry.oldLaui) {
            spacePatches[spaceId].removeEditors.add(entry.oldLaui);
          }
        }
      }

      // Execute createCatalogItem for each modified space
      for (const [spaceId, { addEditors, removeEditors }] of Object.entries(spacePatches)) {
        const access_patch: Record<string, any> = {};

        if (addEditors.size > 0) {
          access_patch.add = {
            editors: Array.from(addEditors).reduce(
              (acc, laui) => {
                acc[`U${laui}`] = '';
                return acc;
              },
              {} as Record<string, string>,
            ),
          };
        }

        if (removeEditors.size > 0) {
          access_patch.remove = {
            editors: Array.from(removeEditors).reduce(
              (acc, laui) => {
                acc[`U${laui}`] = '';
                return acc;
              },
              {} as Record<string, string>,
            ),
          };
        }

        await createCatalogItem({
          name: spaceId,
          item_type: 'folder.doc_wiki',
          parent_laui: docWikiFolder.laui,
          access_patch,
          project_laui: docWikiFolder.project_laui,
          account_laui: docWikiFolder.account_laui,
        });
      }

      // Update parent folder metadata with new user map
      const updatedDocWikiFolder = {
        ...docWikiFolder,
        folder_metadata: {
          ...(docWikiFolder.folder_metadata || {}),
          users: currentConfig,
        },
      };

      await createCatalogItem(updatedDocWikiFolder);

      // Close dialog after successful save
      onClose();
    } catch (error) {
      console.error('Error saving connection configuration:', error);
    } finally {
      setSaving(false);
    }
  };

  return (
    <Dialog open={open} onClose={onClose} maxWidth="md" fullWidth>
      <DialogTitle>Configure Connection Users ({connectorLabel})</DialogTitle>

      <DialogContent dividers>
        {loading ? (
          <Box display="flex" justifyContent="center" alignItems="center" minHeight={200}>
            <CircularProgress size={32} />
          </Box>
        ) : (
          <TableContainer component={Paper} variant="outlined">
            <Table aria-label="user mapping table" size="small">
              <TableHead>
                <TableRow>
                  <TableCell>
                    <strong>{connectorLabel} ID</strong>
                  </TableCell>
                  <TableCell>
                    <strong>{connectorLabel} Display Name</strong>
                  </TableCell>
                  <TableCell>
                    <strong>Mapped User</strong>
                  </TableCell>
                  <TableCell>
                    <strong>Mapped LAUI</strong>
                  </TableCell>
                  <TableCell align="center">
                    <strong>Actions</strong>
                  </TableCell>
                </TableRow>
              </TableHead>
              <TableBody>
                {Object.entries(currentConfig).map(([connectorId, details]) => {
                  const mappedUser = usersList.find((u) => u.laui === details.user_laui);

                  return (
                    <TableRow key={connectorId}>
                      <TableCell>{connectorId}</TableCell>
                      <TableCell>{details.name || 'N/A'}</TableCell>
                      <TableCell style={{ minWidth: 240 }}>
                        <Autocomplete
                          size="small"
                          options={usersList}
                          getOptionLabel={(option) =>
                            `${option.username || option.name} (${option.email})`
                          }
                          value={mappedUser || null}
                          onChange={(_, newValue) => handleUserChange(connectorId, newValue)}
                          renderInput={(params) => (
                            <TextField
                              {...params}
                              placeholder="Search user..."
                              variant="outlined"
                            />
                          )}
                          isOptionEqualToValue={(option, value) => option.laui === value.laui}
                        />
                      </TableCell>
                      <TableCell>
                        <Typography
                          variant="body2"
                          color={mappedUser ? 'textPrimary' : 'textSecondary'}
                        >
                          {details.user_laui || 'Unmapped'}
                        </Typography>
                      </TableCell>
                      <TableCell align="center">
                        <IconButton
                          color="error"
                          size="small"
                          disabled={!details.user_laui}
                          onClick={() => handleRemoveUser(connectorId)}
                          title="Remove mapping"
                        >
                          <DeleteIcon fontSize="small" />
                        </IconButton>
                      </TableCell>
                    </TableRow>
                  );
                })}
              </TableBody>
            </Table>
          </TableContainer>
        )}
      </DialogContent>

      <DialogActions sx={{ px: 3, py: 2 }}>
        <Button onClick={onClose} sx={{ textTransform: 'none' }}>
          Cancel
        </Button>
        <Button
          variant="contained"
          onClick={() => void handleSave()}
          disabled={loading || saving}
          startIcon={saving ? <CircularProgress size={14} color="inherit" /> : null}
          sx={{
            textTransform: 'none',
          }}
        >
          {saving ? 'Saving...' : 'Save Changes'}
        </Button>
      </DialogActions>
    </Dialog>
  );
}
