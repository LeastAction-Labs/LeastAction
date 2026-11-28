/*
 * Copyright (c) 2026 LeastAction Labs, Inc.
 * This file is part of LeastAction and is licensed under the
 * LeastAction Sustainable Use License (see LICENSE.md) or, for files
 * marked EE, the LeastAction Enterprise Edition License (see LICENSE_EE.md).
 * Use of this file outside those terms is not permitted.
 */
import { useEffect, useMemo, useState } from 'react';

import AddIcon from '@mui/icons-material/Add';
import ChatOutlinedIcon from '@mui/icons-material/ChatOutlined';
import ChevronLeftIcon from '@mui/icons-material/ChevronLeft';
import ChevronRightIcon from '@mui/icons-material/ChevronRight';
import ExploreOutlinedIcon from '@mui/icons-material/ExploreOutlined';
import ForumOutlinedIcon from '@mui/icons-material/ForumOutlined';
import GroupsOutlinedIcon from '@mui/icons-material/GroupsOutlined';
import HubOutlinedIcon from '@mui/icons-material/HubOutlined';
import LogoutOutlinedIcon from '@mui/icons-material/LogoutOutlined';
import PsychologyOutlinedIcon from '@mui/icons-material/PsychologyOutlined';
import SchoolOutlinedIcon from '@mui/icons-material/SchoolOutlined';
import SettingsOutlinedIcon from '@mui/icons-material/SettingsOutlined';
import TerminalOutlinedIcon from '@mui/icons-material/TerminalOutlined';
import UploadFileOutlinedIcon from '@mui/icons-material/UploadFileOutlined';
import ViewDayOutlinedIcon from '@mui/icons-material/ViewDayOutlined';
import {
  Box,
  Button,
  Chip,
  CircularProgress,
  Dialog,
  DialogActions,
  DialogContent,
  DialogTitle,
  Divider,
  FormControl,
  FormControlLabel,
  IconButton,
  InputLabel,
  ListItemIcon,
  ListSubheader,
  Menu,
  MenuItem,
  Select,
  Switch,
  TextField,
  ToggleButton,
  ToggleButtonGroup,
  Typography,
} from '@mui/material';
import { useNavigate } from '@tanstack/react-router';

import { useAuth } from '@/contexts/AuthContext';
import { createAgentTask, listThreads, type ThreadSummary } from '@/services/am.service';
import { searchCatalogItems } from '@/services/catalog.service';

import AgentChatTabs from '@/components/am/AgentChatTabs';
import AgentActions, { AgentActionsSidebar } from '@/components/am/AgentActions';
import { STATE_COLOR, type ChatStarter } from '@/components/am/AgentChatSurface';
import Mailbox from '@/components/am/Mailbox';
import MemoryPanel from '@/components/am/MemoryPanel';
import { SCROLL_BRAND } from '@/components/am/scrollFeedShared';
import SkillsPanel from '@/components/am/SkillsPanel';
import ConnectToolDialog from '@/components/am/ConnectToolDialog';
import UploadDocsDialog from '@/components/am/UploadDocsDialog';
import { QuickSearch } from '@/components/ui';

export interface AgentItem {
  laui: string;
  name: string;
  description?: string;
  parent_laui?: string;
  project_laui?: string;
  viewer?: string;
}

interface TeamItem {
  laui: string;
  name: string;
  description?: string;
}

interface TeamGroup {
  team: TeamItem | null; // null = agents not in any team
  agents: AgentItem[];
}

export interface CreateAgentFormData {
  name: string;
  description: string;
  skill_laui: string;
  skill_lauis: string[];
  provider: string;
}

// 'mailbox' | 'config' are the built-in surfaces; a scoped variant may contribute
// its own via `extraViews` + `renderView`.
type AgentView = 'mailbox' | 'config' | 'actions' | (string & {});

/** Catalog search returns either bare items or `{ item: {...} }` wrappers. */
function unwrap<T>(items: unknown[]): T[] {
  return (items || []).map((it) => {
    const rec = it as Record<string, unknown>;
    return (rec && rec.item ? rec.item : rec) as T;
  });
}

interface Props {
  agentTaskLaui?: string;
  threadId?: string;
  view?: AgentView;
  team?: string;
  folder?: string;
  card?: string;
  docTab?: string;
  // A scoped variant reuses this whole surface and only narrows the agent set +
  // label. Everything else — header, mailbox, config — is shared. No variant is
  // registered today; these are extension points.
  title?: string;
  agentFilter?: (agent: AgentItem) => boolean;
  // Renders instead of the chat pane when it returns a node (e.g. a document viewer).
  renderMain?: (agent: AgentItem) => React.ReactNode | null;
  // Optional right rail beside the chat (e.g. skills / context / documents).
  // `threadId` is the ACTIVE tab's thread, so the rail can scope itself to the
  // conversation on screen rather than to the agent as a whole.
  renderRail?: (agent: AgentItem, threadId?: string) => React.ReactNode | null;
  // Extra entries in the header's view switch, contributed by a scoped variant.
  extraViews?: { value: string; label: string; icon?: React.ReactNode }[];
  // Renders a whole extra view's body. Returning a node replaces the sidebar +
  // chat + rail entirely (like Mailbox does); returning null falls through.
  renderView?: (view: AgentView) => React.ReactNode | null;
  /** Shown on a fresh chat instead of the bare placeholder — a scoped variant's
   *  opening screen (e.g. "upload a document to start"). */
  starterFor?: (agent: AgentItem) => ChatStarter | undefined;
  /** Offer the composer's upload / reference-document affordance. */
  attachments?: boolean;
  onSelect: (laui: string | undefined, thread?: string) => void;
  // Shared top-left picker: selects an agent for Config chat AND scopes the
  // Mailbox view to that agent's team — one selection across views.
  onPickAgent?: (laui: string | undefined, teamLaui: string | undefined) => void;
  onViewChange?: (view: AgentView) => void;
  onScrollNav?: (partial: {
    team?: string;
    folder?: string;
    card?: string;
    tab?: string;
  }) => void;
}

/**
 * Dialog for creating a new agent task with fields for:
 * name, description, skill_laui, skill_lauis, provider.
 */
function CreateAgentDialog({
   open,
   onClose,
   team,
 }: {
   open: boolean;
   onClose: () => void;
   team?: string;
 }) {
   const [name, setName] = useState('');
   const [description, setDescription] = useState('');
   const [skillLaui, setSkillLaui] = useState('');
   const [selectedSkills, setSelectedSkills] = useState<Array<{ laui: string; name?: string }>>([]);
   const [provider, setProvider] = useState('anthropic');
   const [access, setAccess] = useState<'team' | 'personal'>('team');
   const [individual, setIndividual] = useState(false);
   const [submitting, setSubmitting] = useState(false);
   const [teamLaui, setTeamLaui] = useState<string | undefined>(team);
   const [limitSkillToTeam, setLimitSkillToTeam] = useState(true);

   // Sync prop changes to state
   useEffect(() => {
     setTeamLaui(team);
   }, [team]);

   const handlePrimarySkillSelect = (item: any) => {
     if (item?.laui) {
       setSkillLaui(item.laui);
     }
   };

   const handleAddAdditionalSkill = (item: any) => {
     if (item?.laui && !selectedSkills.some((s) => s.laui === item.laui)) {
       setSelectedSkills((prev) => [...prev, { laui: item.laui, name: item.name || item.laui }]);
     }
   };

   const handleRemoveSkill = (lauiToRemove: string) => {
     setSelectedSkills((prev) => prev.filter((s) => s.laui !== lauiToRemove));
   };

   const handleAccessChange = (newAccess: 'team' | 'personal') => {
     setAccess(newAccess);
     setIndividual(newAccess === 'personal');
   };

   const handleTeamSelect = (item: any) => {
     if (item?.laui) {
       setTeamLaui(item.laui);
     }
   };

   const resetForm = () => {
     setName('');
     setDescription('');
     setSkillLaui('');
     setSelectedSkills([]);
     setProvider('');
     setAccess('team');
     setIndividual(false);
     setTeamLaui(team);
     setLimitSkillToTeam(true);
   };

   const handleClose = () => {
     resetForm();
     onClose();
   };

   const handleSubmit = async (e: React.FormEvent) => {
     e.preventDefault();
     if (!name.trim() || !skillLaui.trim() || !teamLaui?.trim()) return;

     setSubmitting(true);
     try {
       const skill_lauis = selectedSkills.map((s) => s.laui);

       await createAgentTask({
         name: name.trim(),
         description: description.trim(),
         skill_laui: skillLaui.trim(),
         skill_lauis,
         provider: provider.trim(),
         individual,
         team_laui: teamLaui.trim(),
       });
       handleClose();
     } catch (err) {
       console.error('Failed to create agent:', err);
     } finally {
       setSubmitting(false);
     }
   };

   // Dynamically compute search filters based on toggle state
   const skillFilters = {
     item_type: 'skill',
     ...(limitSkillToTeam && teamLaui ? { parent_laui: teamLaui } : {}),
   };

   const isSubmitDisabled = submitting || !name.trim() || !skillLaui.trim() || !teamLaui?.trim();

   return (
     <Dialog open={open} onClose={handleClose} maxWidth="sm" fullWidth>
       <form onSubmit={handleSubmit}>
         <DialogTitle sx={{ fontWeight: 700, fontSize: '1.1rem' }}>
           Create New Agent Task
         </DialogTitle>
         <DialogContent dividers sx={{ display: 'flex', flexDirection: 'column', gap: 2 }}>
           <TextField
             label="Agent Name"
             placeholder="e.g. Legal Analysis Agent"
             value={name}
             onChange={(e) => setName(e.target.value)}
             required
             fullWidth
             size="small"
           />

           <TextField
             label="Description"
             placeholder="Describe the responsibilities of this agent..."
             value={description}
             onChange={(e) => setDescription(e.target.value)}
             multiline
             rows={3}
             fullWidth
             size="small"
           />

           <FormControl fullWidth size="small">
             <InputLabel id="access-label">Access Scope</InputLabel>
             <Select
               labelId="access-label"
               label="Access Scope"
               value={access}
               onChange={(e) => handleAccessChange(e.target.value as 'team' | 'personal')}
             >
               <MenuItem value="team">Team (Shared)</MenuItem>
               <MenuItem value="personal">Personal (Private)</MenuItem>
             </Select>
           </FormControl>

           <QuickSearch
             label="Team"
             placeholder="Search for team..."
             filters={{ item_type: 'folder.agent_team' }}
             onSelect={handleTeamSelect}
             value={teamLaui}
           />

           <FormControlLabel
             control={
               <Switch
                 checked={limitSkillToTeam}
                 onChange={(e) => setLimitSkillToTeam(e.target.checked)}
                 size="small"
                 disabled={!teamLaui}
               />
             }
             label={
               <Typography sx={{ fontSize: '0.82rem', color: 'var(--text-secondary)' }}>
                 Limit skill search to selected team
               </Typography>
             }
           />

           <QuickSearch
             label="Primary Skill"
             placeholder={
               limitSkillToTeam && teamLaui
                 ? 'Search skills in selected team...'
                 : 'Search all skills...'
             }
             filters={skillFilters}
             onSelect={handlePrimarySkillSelect}
             value={skillLaui}
           />

           <Box>
             <QuickSearch
               label="Add Additional Skills"
               placeholder={
                 limitSkillToTeam && teamLaui
                   ? 'Search skills in selected team...'
                   : 'Search all skills...'
               }
               filters={skillFilters}
               onSelect={handleAddAdditionalSkill}
             />
             {selectedSkills.length > 0 && (
               <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1, mt: 1.5 }}>
                 {selectedSkills.map((skill) => (
                   <Chip
                     key={skill.laui}
                     label={skill.name || skill.laui}
                     onDelete={() => handleRemoveSkill(skill.laui)}
                     size="small"
                     variant="outlined"
                   />
                 ))}
               </Box>
             )}
           </Box>

           <FormControl fullWidth size="small">
             <InputLabel id="provider-label">Provider</InputLabel>
             <Select
               labelId="provider-label"
               label="Provider"
               value={provider}
               onChange={(e) => setProvider(e.target.value)}
               defaultValue='anthropic'
             >
               <MenuItem value="anthropic">Anthropic</MenuItem>
             </Select>
           </FormControl>
         </DialogContent>
         <DialogActions sx={{ px: 3, py: 2 }}>
           <Button onClick={handleClose} disabled={submitting} color="inherit">
             Cancel
           </Button>
           <Button
             type="submit"
             variant="contained"
             disabled={isSubmitDisabled}
             sx={{
               bgcolor: SCROLL_BRAND,
               '&:hover': { bgcolor: '#e15a3a' },
             }}
           >
             {submitting ? <CircularProgress size={20} color="inherit" /> : 'Create Agent'}
           </Button>
         </DialogActions>
       </form>
     </Dialog>
   );
 }

/**
 * AgentExplorer — the AM business-user surface (sibling of ReportExplorer).
 * Left sidebar lists agent teams (`folder.agent_team`) and the agent_tasks you
 * can chat with; the main pane is the chat surface for the selected agent.
 * No more typing a laui — create an agent in the dev view, it shows up here.
 */
export default function AgentExplorer({
  agentTaskLaui,
  threadId,
  view = 'config',
  team,
  folder,
  card,
  docTab,
  title = 'Agents',
  agentFilter,
  renderMain,
  renderRail,
  extraViews,
  renderView,
  starterFor,
  attachments,
  onSelect,
  onPickAgent,
  onViewChange,
  onScrollNav,
}: Props) {
  const [allAgents, setAllAgents] = useState<AgentItem[]>([]);
  const [allTeams, setAllTeams] = useState<TeamItem[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState('');
  const [skillsOpen, setSkillsOpen] = useState(false);
  const [memoryOpen, setMemoryOpen] = useState(false);
  const [uploadOpen, setUploadOpen] = useState(false);
  const [connectOpen, setConnectOpen] = useState(false);
  const [createAgentOpen, setCreateAgentOpen] = useState(false);
  const [feedReloadKey, setFeedReloadKey] = useState(0);
  // Both side panes fold away sideways, leaving a thin strip with the chevron
  // that brings them back — the document viewer needs the width more than the
  // agent list does.
  const [sidebarOpen, setSidebarOpen] = useState(true);
  const [railOpen, setRailOpen] = useState(true);
  const [settingsAnchor, setSettingsAnchor] = useState<null | HTMLElement>(null);
  // Bumped by the sidebar's "New chat"; AgentChatTabs opens a fresh tab on change.
  const [newChatSignal, setNewChatSignal] = useState(0);
  const navigate = useNavigate();
  const { logout } = useAuth();

  // Precompute the custom view once so rendering it does not mount/fetch twice.
  const viewNode = renderView?.(view);

  // Settings menu: switch to another surface (persists the preference so the
  // bare "/" landing remembers it) or sign out.
  const switchView = (mode: 'business' | 'developer', to: '/explore' | '/path') => {
    localStorage.setItem('la_view_mode', mode);
    setSettingsAnchor(null);
    void navigate({ to, search: {} });
  };
  const handleLogout = async () => {
    setSettingsAnchor(null);
    await logout();
    void navigate({ to: '/public/login', search: {} });
  };

  useEffect(() => {
    const load = async () => {
      setLoading(true);
      setError('');
      try {
        const [agentRes, teamRes] = await Promise.all([
          searchCatalogItems('agent_task', false, {
            perPage: 200,
            projection: ['name', 'description', 'parent_laui', 'project_laui', 'viewer'],
          }),
          searchCatalogItems('folder.agent_team', false, {
            perPage: 200,
            projection: ['name', 'description'],
          }),
        ]);
        setAllAgents(unwrap<AgentItem>(agentRes?.items ?? []));
        setAllTeams(unwrap<TeamItem>(teamRes?.items ?? []));
      } catch {
        setError('Failed to load agents.');
      } finally {
        setLoading(false);
      }
    };
    void load();
  }, []);

  // A scoped surface narrows the agents, and the team picker follows:
  // only teams that still have an agent remain selectable.
  const agents = useMemo(
    () => (agentFilter ? allAgents.filter(agentFilter) : allAgents),
    [allAgents, agentFilter],
  );
  const teams = useMemo(() => {
    if (!agentFilter) return allTeams;
    const kept = new Set(agents.map((a) => a.parent_laui).filter(Boolean));
    return allTeams.filter((t) => kept.has(t.laui));
  }, [allTeams, agents, agentFilter]);

  const groups = useMemo<TeamGroup[]>(() => {
    const byTeam = new Map<string, AgentItem[]>();
    const orphans: AgentItem[] = [];
    const teamLauis = new Set(teams.map((t) => t.laui));
    for (const a of agents) {
      if (a.parent_laui && teamLauis.has(a.parent_laui)) {
        const arr = byTeam.get(a.parent_laui) ?? [];
        arr.push(a);
        byTeam.set(a.parent_laui, arr);
      } else {
        orphans.push(a);
      }
    }
    const teamGroups: TeamGroup[] = teams
      .map((t) => ({ team: t, agents: byTeam.get(t.laui) ?? [] }))
      .filter((g) => g.agents.length > 0);
    if (orphans.length) teamGroups.push({ team: null, agents: orphans });
    return teamGroups;
  }, [agents, teams]);

  const teamAgents = useMemo(
    () => (team ? agents.filter((a) => a.parent_laui === team) : agents),
    [agents, team],
  );

  const selected = useMemo(
    () => agents.find((a) => a.laui === agentTaskLaui),
    [agents, agentTaskLaui],
  );

  // Config sidebar shows only the selected team's agents (many per team) —
  // switch teams from the top dropdown. No team selected → show every team.
  const sidebarGroups = useMemo(
    () => (team ? groups.filter((g) => g.team?.laui === team) : groups),
    [groups, team],
  );

  // One selection drives everything: pick an agent (top dropdown, sidebar or
  // home cards) → select it for Config and scope Inbox/Document to its team.
  // Resolved once, so the rail's toggle strip appears only when there is in
  // fact a rail to fold — the plain /agents surface has none.
  const rail = selected ? renderRail?.(selected, threadId) : null;

  const pickAgent = (laui?: string) => {
    const ag = laui ? agents.find((a) => a.laui === laui) : undefined;
    if (onPickAgent) onPickAgent(laui, ag?.parent_laui);
    else onSelect(laui);
  };

  return (
    <Box
      sx={{
        height: '100vh',
        display: 'flex',
        flexDirection: 'column',
        bgcolor: 'var(--bg-primary)',
      }}
    >
      {/* Header */}
      <Box
        sx={{
          px: 2.5,
          py: 1.5,
          borderBottom: '1px solid var(--border-color, rgba(0,0,0,0.08))',
          display: 'flex',
          alignItems: 'center',
          gap: 1,
        }}
      >
        <ForumOutlinedIcon sx={{ fontSize: 20, color: SCROLL_BRAND }} />
        <Typography sx={{ fontSize: '0.95rem', fontWeight: 800, color: 'var(--text-primary)' }}>
          {title}
        </Typography>
        {/* Shared team picker — same dropdown across Config / Inbox / Document.
            Teams only (agents can be hundreds); pick the agent in the Config
            sidebar. Switching team clears the selected agent. */}
        <Typography sx={{ ml: 0.5, fontSize: '0.85rem', color: 'var(--text-secondary)' }}>/</Typography>
        <Select
          value={team ?? ''}
          onChange={(e) => {
            const t = e.target.value || undefined;
            if (onPickAgent) onPickAgent(undefined, t);
            else onScrollNav?.({ team: t, card: undefined });
          }}
          displayEmpty
          size="small"
          variant="standard"
          disableUnderline
          renderValue={(v) => {
            const t = teams.find((tm) => tm.laui === v);
            return t ? t.name : 'All teams';
          }}
          sx={{
            ml: 0.5,
            fontSize: '0.85rem',
            fontWeight: 600,
            color: 'var(--text-secondary)',
            '& .MuiSelect-select': { py: 0.25 },
          }}
        >
          <MenuItem value="" sx={{ fontSize: '0.82rem' }}>All teams</MenuItem>
          {teams.map((t) => (
            <MenuItem key={t.laui} value={t.laui} sx={{ fontSize: '0.82rem' }}>
              {t.name}
            </MenuItem>
          ))}
        </Select>
        <Box sx={{ flex: 1 }} />
        {view === 'mailbox' && (
          <>
            <Button
              size="small"
              startIcon={<HubOutlinedIcon sx={{ fontSize: 18 }} />}
              onClick={() => setConnectOpen(true)}
              sx={{ color: SCROLL_BRAND, textTransform: 'none' }}
            >
              Connect a tool
            </Button>
            <Button
              size="small"
              startIcon={<UploadFileOutlinedIcon sx={{ fontSize: 18 }} />}
              onClick={() => setUploadOpen(true)}
              sx={{ ml: 1, color: SCROLL_BRAND, textTransform: 'none' }}
            >
              Add document
            </Button>
          </>
        )}
        {selected && view === 'config' && (
          <>
            <Button
              size="small"
              startIcon={<PsychologyOutlinedIcon sx={{ fontSize: 18 }} />}
              onClick={() => setMemoryOpen(true)}
              sx={{ ml: 1, color: SCROLL_BRAND, textTransform: 'none' }}
            >
              Memory
            </Button>
            <Button
              size="small"
              startIcon={<SchoolOutlinedIcon sx={{ fontSize: 18 }} />}
              onClick={() => setSkillsOpen(true)}
              sx={{ color: SCROLL_BRAND, textTransform: 'none' }}
            >
              Skills
            </Button>
          </>
        )}
        {/* View switch — kept at the far right of the header */}
        <ToggleButtonGroup
          size="small"
          exclusive
          value={view}
          onChange={(_, v) => v && onViewChange?.(v)}
          sx={{
            ml: 1.5,
            '& .MuiToggleButton-root.Mui-selected': {
              color: '#fff',
              bgcolor: SCROLL_BRAND,
              '&:hover': { bgcolor: '#e15a3a' },
            },
          }}
        >
          <ToggleButton value="mailbox" sx={{ textTransform: 'none', px: 1.25, py: 0.25, gap: 0.5 }}>
            <ViewDayOutlinedIcon sx={{ fontSize: 16 }} /> Mailbox
          </ToggleButton>
          <ToggleButton value="config" sx={{ textTransform: 'none', px: 1.25, py: 0.25, gap: 0.5 }}>
            <ChatOutlinedIcon sx={{ fontSize: 16 }} /> Config
          </ToggleButton>
          {(extraViews ?? []).map((v) => (
            <ToggleButton
              key={v.value}
              value={v.value}
              sx={{ textTransform: 'none', px: 1.25, py: 0.25, gap: 0.5 }}
            >
              {v.icon} {v.label}
            </ToggleButton>
          ))}
        </ToggleButtonGroup>

        {/* Settings — change surface / sign out */}
        <IconButton
          size="small"
          onClick={(e) => setSettingsAnchor(e.currentTarget)}
          sx={{ ml: 1, color: 'var(--text-secondary)' }}
        >
          <SettingsOutlinedIcon sx={{ fontSize: 20 }} />
        </IconButton>
        <Menu
          anchorEl={settingsAnchor}
          open={Boolean(settingsAnchor)}
          onClose={() => setSettingsAnchor(null)}
          anchorOrigin={{ vertical: 'bottom', horizontal: 'right' }}
          transformOrigin={{ vertical: 'top', horizontal: 'right' }}
        >
          <ListSubheader sx={{ fontSize: '0.68rem', fontWeight: 700, textTransform: 'uppercase', letterSpacing: '0.06em', lineHeight: 2.4, bgcolor: 'transparent' }}>
            Change view
          </ListSubheader>
          <MenuItem onClick={() => switchView('business', '/explore')} sx={{ fontSize: '0.85rem' }}>
            <ListItemIcon><ExploreOutlinedIcon sx={{ fontSize: 18 }} /></ListItemIcon>
            Explorer view
          </MenuItem>
          <MenuItem onClick={() => switchView('developer', '/path')} sx={{ fontSize: '0.85rem' }}>
            <ListItemIcon><TerminalOutlinedIcon sx={{ fontSize: 18 }} /></ListItemIcon>
            Developer view
          </MenuItem>
          <Divider />
          <MenuItem onClick={() => void handleLogout()} sx={{ fontSize: '0.85rem' }}>
            <ListItemIcon><LogoutOutlinedIcon sx={{ fontSize: 18 }} /></ListItemIcon>
            Log out
          </MenuItem>
        </Menu>
      </Box>

      {viewNode ? (
        viewNode
      ) : view === 'mailbox' || view === 'actions' ? (
        <Mailbox
          agents={agents}
          teams={teams}
          teamLaui={team}
          folder={folder}
          card={card}
          docTab={docTab}
          onNav={onScrollNav ?? (() => {})}
          reloadSignal={feedReloadKey}
          railFooter={
            <AgentActionsSidebar
              agents={teamAgents}
              selectedAgentLaui={agentTaskLaui}
              active={view === 'actions'}
              onOpen={() => onViewChange?.('actions')}
            />
          }
          mainOverride={
            view === 'actions' ? (
              <AgentActions
                agents={teamAgents}
                selectedAgentLaui={agentTaskLaui}
                onBack={() => onViewChange?.('mailbox')}
                onOpenCard={(wikiLaui) => {
                  onViewChange?.('mailbox');
                  onScrollNav?.({ card: wikiLaui });
                }}
              />
            ) : undefined
          }
        />
      ) : (
      <Box sx={{ flex: 1, display: 'flex', minHeight: 0 }}>
        {/* Sidebar — matches the Inbox left column. Collapsed, it keeps only the
            strip carrying its own re-open chevron. */}
        <Box
          sx={{
            width: sidebarOpen ? 320 : 34,
            flexShrink: 0,
            borderRight: '1px solid var(--border-color, rgba(0,0,0,0.08))',
            bgcolor: 'var(--bg-secondary, #fafafa)',
            display: 'flex',
            flexDirection: 'column',
            overflow: 'hidden',
            transition: 'width 160ms ease',
          }}
        >
          <Box
            sx={{
              display: 'flex',
              justifyContent: sidebarOpen ? 'flex-end' : 'center',
              px: sidebarOpen ? 0.5 : 0,
              pt: 0.5,
              flexShrink: 0,
            }}
          >
            <IconButton
              size="small"
              onClick={() => setSidebarOpen((o) => !o)}
              title={sidebarOpen ? 'Collapse agents' : 'Expand agents'}
              aria-label={sidebarOpen ? 'Collapse agents' : 'Expand agents'}
              sx={{ color: 'var(--text-secondary)' }}
            >
              {sidebarOpen ? (
                <ChevronLeftIcon sx={{ fontSize: 18 }} />
              ) : (
                <ChevronRightIcon sx={{ fontSize: 18 }} />
              )}
            </IconButton>
          </Box>
          {sidebarOpen && (
          <>
          {/* Create new agent task button */}
          <Box sx={{ p: 1.5, borderBottom: '1px solid var(--border-color, rgba(0,0,0,0.08))' }}>
            <Button
              fullWidth
              variant="outlined"
              size="small"
              startIcon={<AddIcon sx={{ fontSize: 16 }} />}
              onClick={() => setCreateAgentOpen(true)}
              sx={{
                color: SCROLL_BRAND,
                borderColor: SCROLL_BRAND,
                textTransform: 'none',
                fontWeight: 600,
                fontSize: '0.82rem',
                '&:hover': {
                  borderColor: '#e15a3a',
                  bgcolor: 'rgba(235, 94, 62, 0.04)',
                },
              }}
            >
              Create new agent
            </Button>
          </Box>

          <Box sx={{ flex: 1, overflow: 'auto', py: 1 }}>
          {loading ? (
            <Box sx={{ display: 'flex', justifyContent: 'center', mt: 4 }}>
              <CircularProgress size={20} />
            </Box>
          ) : error ? (
            <Typography sx={{ px: 2, py: 1, fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
              {error}
            </Typography>
          ) : sidebarGroups.length === 0 ? (
            <Typography sx={{ px: 2, py: 1, fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
              No agents yet. Create an agent_task in the dev view.
            </Typography>
          ) : (
            sidebarGroups.map((g) => (
              <Box key={g.team?.laui ?? 'orphans'} sx={{ mb: 1.5 }}>
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 0.5, px: 2, py: 0.75 }}>
                  <GroupsOutlinedIcon sx={{ fontSize: 14, color: 'var(--text-secondary)' }} />
                  <Typography
                    sx={{
                      fontSize: '0.7rem',
                      fontWeight: 700,
                      color: 'var(--text-secondary)',
                      textTransform: 'uppercase',
                      letterSpacing: '0.06em',
                    }}
                  >
                    {g.team?.name ?? 'Agents'}
                  </Typography>
                </Box>
                {g.agents.map((a) => {
                  const active = a.laui === agentTaskLaui;
                  return (
                    <Box key={a.laui}>
                      <Box
                        onClick={() => pickAgent(a.laui)}
                        sx={{
                          px: 1.75,
                          py: 0.9,
                          cursor: 'pointer',
                          borderLeft: active ? `3px solid ${SCROLL_BRAND}` : '3px solid transparent',
                          bgcolor: active ? 'var(--bg-selected)' : 'transparent',
                          '&:hover': { bgcolor: active ? 'var(--bg-selected)' : 'var(--bg-tertiary)' },
                        }}
                      >
                        <Typography
                          sx={{
                            fontSize: '0.85rem',
                            fontWeight: active ? 700 : 500,
                            color: 'var(--text-primary)',
                          }}
                        >
                          {a.name}
                        </Typography>
                      </Box>
                      {/* This agent's own chats, nested directly beneath it —
                          where you look to resume a matter. */}
                      {active && (
                        <AgentSessions
                          agentTaskLaui={a.laui}
                          activeThreadId={threadId}
                          onPick={(tid) => onSelect(a.laui, tid)}
                          onNew={() => {
                            onSelect(a.laui, undefined);
                            setNewChatSignal((n) => n + 1);
                          }}
                        />
                      )}
                    </Box>
                  );
                })}
              </Box>
            ))
          )}
          </Box>
          <AgentActionsSidebar
            agents={agents}
            selectedAgentLaui={agentTaskLaui}
            onOpen={() => onViewChange?.('actions')}
          />
          </>
          )}
        </Box>

        {/* Main pane */}
        <Box sx={{ flex: 1, minWidth: 0, display: 'flex', flexDirection: 'column' }}>
          {selected && renderMain?.(selected) ? (
            renderMain(selected)
          ) : selected ? (
            <AgentChatTabs
              key={selected.laui}
              agentTaskLaui={selected.laui}
              agentName={selected.name}
              initialThreadId={agentTaskLaui === selected.laui ? threadId : undefined}
              onActiveThread={(t) => onSelect(selected.laui, t)}
              newChatSignal={newChatSignal}
              starter={starterFor?.(selected)}
              attachments={attachments}
              teamLaui={selected.parent_laui}
            />
          ) : (
            <HomeView groups={groups} loading={loading} onSelect={pickAgent} />
          )}
        </Box>

        {/* Right rail — read-only view of what the agent is working with. Only
            once an agent is picked; the landing page stays a calm two-pane. Its
            chevron lives on a strip that stays put whether the rail is open or
            folded away. */}
        {selected && rail && (
          <>
            <Box
              sx={{
                width: 30,
                flexShrink: 0,
                borderLeft: '1px solid var(--border-color, rgba(0,0,0,0.08))',
                bgcolor: 'var(--bg-secondary, #fafafa)',
                display: 'flex',
                justifyContent: 'center',
                pt: 0.5,
              }}
            >
              <IconButton
                size="small"
                onClick={() => setRailOpen((o) => !o)}
                title={railOpen ? 'Collapse panel' : 'Expand panel'}
                aria-label={railOpen ? 'Collapse panel' : 'Expand panel'}
                sx={{ color: 'var(--text-secondary)' }}
              >
                {railOpen ? (
                  <ChevronRightIcon sx={{ fontSize: 18 }} />
                ) : (
                  <ChevronLeftIcon sx={{ fontSize: 18 }} />
                )}
              </IconButton>
            </Box>
            {railOpen && rail}
          </>
        )}
      </Box>
      )}

      {selected && view === 'config' && (
        <>
          <SkillsPanel
            open={skillsOpen}
            agentTaskLaui={selected.laui}
            agentName={selected.name}
            onClose={() => setSkillsOpen(false)}
          />
          <MemoryPanel
            open={memoryOpen}
            agentTaskLaui={selected.laui}
            agentName={selected.name}
            onClose={() => setMemoryOpen(false)}
          />
        </>
      )}

      <UploadDocsDialog
        open={uploadOpen}
        onClose={() => setUploadOpen(false)}
        onCreated={() => {
          setFeedReloadKey((k) => k + 1);
          onViewChange?.('mailbox');
          onScrollNav?.({ folder: 'documents', card: undefined });
        }}
      />

      <ConnectToolDialog
        open={connectOpen}
        onClose={() => setConnectOpen(false)}
        teamLaui={team}
        onConnected={() => setFeedReloadKey((k) => k + 1)}
      />

      <CreateAgentDialog
        open={createAgentOpen}
        onClose={() => setCreateAgentOpen(false)}
      />
    </Box>
  );
}

/**
 * The selected agent's past conversations, listed inline under it. Clicking one
 * resumes it; the chat surface reopens that thread's transcript. Refreshes on a
 * slow interval so a session started just now shows up without a reload.
 */
function AgentSessions({
  agentTaskLaui,
  activeThreadId,
  onPick,
  onNew,
}: {
  agentTaskLaui: string;
  activeThreadId?: string;
  onPick: (threadId: string) => void;
  onNew: () => void;
}) {
  const [threads, setThreads] = useState<ThreadSummary[]>([]);

  useEffect(() => {
    let stop = false;
    const load = () =>
      listThreads(agentTaskLaui)
        .then((t) => {
          if (!stop) setThreads(t);
        })
        .catch(() => {
          if (!stop) setThreads([]);
        });
    void load();
    const id = setInterval(() => void load(), 15000);
    return () => {
      stop = true;
      clearInterval(id);
    };
  }, [agentTaskLaui]);

  return (
    <Box sx={{ pb: 0.5 }}>
      <Box
        onClick={onNew}
        sx={{
          display: 'flex',
          alignItems: 'center',
          gap: 0.5,
          pl: 3.5,
          pr: 1.75,
          py: 0.6,
          cursor: 'pointer',
          color: SCROLL_BRAND,
          '&:hover': { bgcolor: 'var(--bg-tertiary)' },
        }}
      >
        <AddIcon sx={{ fontSize: 14 }} />
        <Typography sx={{ fontSize: '0.75rem', fontWeight: 600 }}>New chat</Typography>
      </Box>
      {threads.length === 0 ? (
        <Typography
          sx={{
            pl: 3.5,
            pr: 1.75,
            py: 0.4,
            fontSize: '0.72rem',
            lineHeight: 1.5,
            color: 'var(--text-secondary)',
          }}
        >
          No chats yet — start a new one above.
        </Typography>
      ) : (
          threads.map((t) => {
          console.log(t)
          const on = t.laui === activeThreadId;
          return (
            <Box
              key={t.laui}
              onClick={() => onPick(t.laui)}
              title={t.title || t.laui}
              sx={{
                display: 'flex',
                alignItems: 'center',
                gap: 0.75,
                pl: 3.5,
                pr: 1.75,
                py: 0.5,
                cursor: 'pointer',
                bgcolor: on ? 'var(--bg-tertiary)' : 'transparent',
                '&:hover': { bgcolor: 'var(--bg-tertiary)' },
              }}
            >
              <Box
                sx={{
                  width: 6,
                  height: 6,
                  borderRadius: '50%',
                  flexShrink: 0,
                  bgcolor: STATE_COLOR[t.state ?? ''] ?? 'var(--text-dim)',
                }}
              />
              <Typography
                noWrap
                sx={{
                  flex: 1,
                  minWidth: 0,
                  fontSize: '0.76rem',
                  fontWeight: on ? 600 : 400,
                  color: on ? 'var(--text-primary)' : 'var(--text-secondary)',
                }}
              >
                {t.title || `Chat ${t.laui.slice(0, 8)}`}
              </Typography>
            </Box>
          );
        })
      )}
    </Box>
  );
}

function HomeView({
  groups,
  loading,
  onSelect,
}: {
  groups: TeamGroup[];
  loading: boolean;
  onSelect: (laui: string) => void;
}) {
  if (loading) {
    return (
      <Box sx={{ display: 'flex', justifyContent: 'center', alignItems: 'center', flex: 1 }}>
        <CircularProgress size={22} />
      </Box>
    );
  }
  return (
    <Box sx={{ flex: 1, overflow: 'auto', p: 3 }}>
      <Typography sx={{ fontSize: '1rem', fontWeight: 700, color: 'var(--text-primary)', mb: 0.5 }}>
        Pick an agent to start chatting
      </Typography>
      <Typography sx={{ fontSize: '0.85rem', color: 'var(--text-secondary)', mb: 3 }}>
        Agents you create in the dev view appear here.
      </Typography>
      {groups.map((g) => (
        <Box key={g.team?.laui ?? 'orphans'} sx={{ mb: 3 }}>
          <Typography
            sx={{
              fontSize: '0.72rem',
              fontWeight: 700,
              color: 'var(--text-secondary)',
              textTransform: 'uppercase',
              letterSpacing: '0.06em',
              mb: 1,
            }}
          >
            {g.team?.name ?? 'Agents'}
          </Typography>
          <Box sx={{ display: 'flex', flexWrap: 'wrap', gap: 1.5 }}>
            {g.agents.map((a) => (
              <Box
                key={a.laui}
                onClick={() => onSelect(a.laui)}
                sx={{
                  width: 280,
                  p: 2,
                  borderRadius: 2,
                  border: '1px solid var(--border-color, rgba(0,0,0,0.08))',
                  cursor: 'pointer',
                  transition: 'all 0.15s',
                  '&:hover': {
                    borderColor: 'var(--accent, #7c3aed)',
                    boxShadow: '0 2px 8px rgba(0,0,0,0.06)',
                  },
                }}
              >
                <Box sx={{ display: 'flex', alignItems: 'center', gap: 1, mb: 0.5 }}>
                  <ForumOutlinedIcon sx={{ fontSize: 18, color: 'var(--accent, #7c3aed)' }} />
                  <Typography sx={{ fontSize: '0.9rem', fontWeight: 600, color: 'var(--text-primary)' }}>
                    {a.name}
                  </Typography>
                </Box>
                <Typography sx={{ fontSize: '0.8rem', color: 'var(--text-secondary)' }}>
                  {a.description || 'Conversational agent.'}
                </Typography>
              </Box>
            ))}
          </Box>
        </Box>
      ))}
    </Box>
  );
}
