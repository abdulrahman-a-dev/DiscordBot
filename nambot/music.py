import asyncio
import os
import shutil
from collections import defaultdict
from contextlib import suppress

import aiohttp
from bs4 import BeautifulSoup
import discord
import mafic
import yt_dlp


def patch_mafic_voice_update_for_dave():
    if getattr(mafic.Node, "_nambot_dave_patch", False):
        return

    def _voice_update_with_channel(self, guild_id: int, session_id: str, data):
        if data["endpoint"] is None:
            raise ValueError("Discord did not provide an endpoint.")

        voice_payload = {
            "sessionId": session_id,
            "endpoint": data["endpoint"],
            "token": data["token"],
        }

        try:
            player = self.get_player(guild_id)
            channel = getattr(player, "channel", None)
            channel_id = getattr(channel, "id", None)
            if channel_id:
                voice_payload["channelId"] = str(channel_id)
        except Exception:
            pass

        return self._Node__request(
            "PATCH",
            f"sessions/{self._session_id}/players/{guild_id}",
            {"voice": voice_payload},
        )

    mafic.Node.voice_update = _voice_update_with_channel
    mafic.Node._nambot_dave_patch = True


class MusicManager:
    def __init__(self, bot, send_log=None):
        self.bot = bot
        self.send_log = send_log
        self.configured_mode = os.getenv("MUSIC_BACKEND", "auto").strip().lower() or "auto"
        if self.configured_mode not in {"auto", "native", "lavalink"}:
            self.configured_mode = "auto"

        self.lavalink_host = os.getenv("LAVALINK_HOST", "127.0.0.1")
        self.lavalink_port = int(os.getenv("LAVALINK_PORT", "2333"))
        self.lavalink_password = os.getenv("LAVALINK_PASSWORD", "changeme")
        self.ffmpeg_path = os.path.join(os.getcwd(), "ffmpeg.exe")
        if not os.path.exists(self.ffmpeg_path):
            self.ffmpeg_path = "ffmpeg"
        self.ytdlp_proxy = os.getenv("YTDLP_PROXY", "").strip()
        self.ytdlp_source_address = os.getenv("YTDLP_SOURCE_ADDRESS", "0.0.0.0").strip() or "0.0.0.0"
        self.ytdlp_js_runtimes = self._resolve_js_runtimes()
        self.ytdlp_remote_components = self._resolve_remote_components()
        self.ytdlp_player_clients = self._resolve_player_clients()

        patch_mafic_voice_update_for_dave()
        self.lavalink_pool = mafic.NodePool(bot)
        self.lavalink_ready = False
        self._lavalink_connect_lock = asyncio.Lock()

        self.guild_backend_state = defaultdict(
            lambda: {
                "active_backend": None,
                "last_fallback_reason": None,
            }
        )

        self.native_queues = defaultdict(list)
        self.native_current = {}
        self.native_start_errors = {}

        self.lavalink_queues = defaultdict(list)
        self.lavalink_retry_tasks = {}

    def _state(self, guild_id):
        return self.guild_backend_state[guild_id]

    async def _log(self, guild, message):
        if self.send_log and guild:
            try:
                await self.send_log(guild, message)
            except Exception:
                pass

    async def _probe_lavalink_server(self, timeout=1.5):
        try:
            reader, writer = await asyncio.wait_for(
                asyncio.open_connection(self.lavalink_host, self.lavalink_port),
                timeout=timeout,
            )
        except Exception:
            return False

        writer.close()
        with suppress(Exception):
            await writer.wait_closed()
        return True

    def _all_lavalink_nodes(self):
        try:
            return list(self.lavalink_pool.label_to_node.values())
        except Exception:
            return []

    def _has_lavalink_node(self):
        raw_nodes = self._all_lavalink_nodes()
        if raw_nodes:
            for node in raw_nodes:
                if getattr(node, "available", False):
                    return True
                ready_event = getattr(node, "_ready", None)
                if ready_event and getattr(ready_event, "is_set", lambda: False)():
                    return True
                if getattr(node, "_ws", None) is not None:
                    return True
                if getattr(node, "_session_id", None):
                    return True
        if self.lavalink_pool.nodes:
            return True
        try:
            mafic.NodePool.get_random_node()
            return True
        except Exception:
            return False

    async def get_status(self, guild_id):
        state = self._state(guild_id)
        guild = self.bot.get_guild(guild_id)
        player = self._get_lavalink_player(guild) if guild else None
        player_active = bool(player and (player.is_connected() or self._has_bot_voice_presence(player)))
        raw_nodes = self._all_lavalink_nodes()
        server_reachable = await self._probe_lavalink_server()
        lavalink_ready = self.lavalink_ready or self._has_lavalink_node() or player_active or server_reachable
        self.lavalink_ready = lavalink_ready
        return {
            "configured_mode": self.configured_mode,
            "active_backend": "lavalink" if player_active else (state["active_backend"] or "none"),
            "last_fallback_reason": state["last_fallback_reason"] or "None",
            "lavalink_ready": lavalink_ready,
            "lavalink_nodes": len(self.lavalink_pool.nodes),
            "lavalink_raw_nodes": len(raw_nodes),
            "lavalink_server_reachable": server_reachable,
        }

    async def on_ready(self):
        if self.configured_mode in {"auto", "lavalink"}:
            await self.ensure_lavalink_node()

    async def join(self, interaction):
        if self.configured_mode == "lavalink":
            success, result = await self._lavalink_join(interaction)
            if success:
                self._state(interaction.guild.id)["active_backend"] = "lavalink"
            return success, result

        if self.configured_mode == "native":
            success, result = await self._native_join(interaction)
            if success:
                self._state(interaction.guild.id)["active_backend"] = "native"
            return success, result

        success, result = await self._native_join(interaction)
        if success:
            self._state(interaction.guild.id)["active_backend"] = "native"
            return True, result

        return await self._fallback_to_lavalink(interaction, result, join_only=True)

    async def leave(self, interaction):
        guild_id = interaction.guild.id
        self.native_queues[guild_id].clear()
        self.native_current.pop(guild_id, None)
        self.native_start_errors.pop(guild_id, None)
        await self._disconnect_native(interaction.guild)

        self.lavalink_queues[guild_id].clear()
        self._cancel_lavalink_retry(guild_id)
        player = self._get_lavalink_player(interaction.guild)
        if player:
            try:
                await player.disconnect(force=True)
            except Exception:
                pass

        self._state(guild_id)["active_backend"] = None
        return True, "Disconnected."

    async def play(self, interaction, query):
        guild_id = interaction.guild.id
        active_backend = self._state(guild_id)["active_backend"]

        if self.configured_mode == "lavalink" or active_backend == "lavalink":
            return await self._lavalink_play(interaction, query)

        if self.configured_mode == "native":
            return await self._native_play(interaction, query, allow_fallback=False)

        native_success, native_message = await self._native_play(interaction, query, allow_fallback=False)
        if native_success:
            self._state(guild_id)["active_backend"] = "native"
            return True, native_message

        return await self._fallback_to_lavalink(interaction, native_message, query=query)

    async def show_queue(self, interaction):
        guild_id = interaction.guild.id
        active_backend = self._state(guild_id)["active_backend"]
        if self.configured_mode == "lavalink" or active_backend == "lavalink":
            queue = self.lavalink_queues[guild_id]
            if not queue:
                return False, "Queue is empty."
            lines = [f"{idx + 1}. {getattr(track, 'title', str(track))}" for idx, track in enumerate(queue)]
            return True, "**Music Queue:**\n" + "\n".join(lines)

        queue = self.native_queues[guild_id]
        current = self.native_current.get(guild_id)
        if not queue and not current:
            return False, "Queue is empty."
        lines = []
        if current:
            lines.append(f"Now Playing: {current['title']}")
        lines.extend(f"{idx + 1}. {track['title']}" for idx, track in enumerate(queue))
        return True, "**Music Queue:**\n" + "\n".join(lines)

    async def stop(self, interaction):
        guild_id = interaction.guild.id
        self.native_queues[guild_id].clear()
        self.native_current.pop(guild_id, None)
        vc = interaction.guild.voice_client
        if vc and not isinstance(vc, mafic.Player):
            try:
                vc.stop()
            except Exception:
                pass

        self.lavalink_queues[guild_id].clear()
        self._cancel_lavalink_retry(guild_id)
        player = self._get_lavalink_player(interaction.guild)
        if player and player.current:
            await player.stop()
        return True, "Music stopped and queue cleared."

    async def skip(self, interaction):
        guild_id = interaction.guild.id
        player = self._get_lavalink_player(interaction.guild)
        if player and player.current and self._state(guild_id)["active_backend"] == "lavalink":
            await player.stop()
            return True, "Skipped!"

        vc = interaction.guild.voice_client
        if vc and not isinstance(vc, mafic.Player) and vc.is_playing():
            vc.stop()
            return True, "Skipped!"

        return False, "Nothing playing."

    async def music_backend_summary(self, guild_id):
        if self.configured_mode in {"auto", "lavalink"} and not self._has_lavalink_node():
            await self.ensure_lavalink_node()
        status = await self.get_status(guild_id)
        embed = discord.Embed(title="Music Backend Status", color=discord.Color.blurple())
        embed.add_field(name="Configured Mode", value=status["configured_mode"], inline=True)
        embed.add_field(name="Active Backend", value=status["active_backend"], inline=True)
        embed.add_field(name="Lavalink Ready", value=str(status["lavalink_ready"]), inline=True)
        embed.add_field(name="Lavalink Nodes", value=str(status["lavalink_nodes"]), inline=True)
        embed.add_field(name="Raw Nodes", value=str(status["lavalink_raw_nodes"]), inline=True)
        embed.add_field(name="Port Reachable", value=str(status["lavalink_server_reachable"]), inline=True)
        embed.add_field(name="Last Fallback Reason", value=status["last_fallback_reason"], inline=False)
        print(
            "music_backend_summary | "
            f"ready={status['lavalink_ready']} "
            f"nodes={status['lavalink_nodes']} "
            f"raw_nodes={status['lavalink_raw_nodes']} "
            f"reachable={status['lavalink_server_reachable']} "
            f"active={status['active_backend']}"
        )
        return embed

    async def on_track_end(self, event):
        reason = str(event.reason).upper()
        if reason == "REPLACED":
            return
        await self._lavalink_play_next(event.player.guild)

    async def on_track_start(self, event):
        title = getattr(event.track, "title", "Unknown")
        print(f"Track started: {title}")

    async def on_track_exception(self, event):
        print(f"Track exception: {event.exception}")
        await self._lavalink_play_next(event.player.guild)

    async def on_track_stuck(self, event):
        print("Track stuck, trying next track...")
        await self._lavalink_play_next(event.player.guild)

    async def on_websocket_closed(self, event):
        player = getattr(event, "player", None)
        guild = getattr(player, "guild", None)
        channel = getattr(player, "channel", None)
        print(
            f"Voice websocket closed: code={event.code} reason={event.reason} "
            f"by_discord={event.by_discord} "
            f"guild={getattr(guild, 'id', 'unknown')} "
            f"channel={getattr(channel, 'id', 'unknown')}"
        )

    async def on_node_unavailable(self, node):
        self.lavalink_ready = False
        print(f"Lavalink node unavailable: {node.label}")

    async def on_node_ready(self, node):
        self.lavalink_ready = True
        print(f"Lavalink node ready: {node.label}")

    async def _fallback_to_lavalink(self, interaction, reason, query=None, join_only=False):
        guild_id = interaction.guild.id
        state = self._state(guild_id)
        state["active_backend"] = "lavalink"
        state["last_fallback_reason"] = reason
        await self._log(interaction.guild, f"MUSIC FALLBACK | Guild: {interaction.guild} | Reason: {reason}")

        success, result = await self._lavalink_join(interaction)
        if not success:
            return False, f"Native backend failed: {reason}. Lavalink fallback also failed: {result}"

        if join_only:
            return True, f"Joined {interaction.user.voice.channel.mention} using Lavalink fallback."

        if query is None:
            return True, f"Switched backend to Lavalink. Reason: {reason}"

        player = self._get_lavalink_player(interaction.guild)
        if not player:
            return False, "Lavalink connected, but no player is available yet."
        return await self._lavalink_play_with_player(interaction, player, query)

    async def _native_join(self, interaction):
        if not interaction.user.voice or not interaction.user.voice.channel:
            return False, "You are not in a voice channel."

        target_channel = interaction.user.voice.channel
        existing_client = interaction.guild.voice_client
        if existing_client and isinstance(existing_client, mafic.Player):
            try:
                await existing_client.disconnect(force=True)
            except Exception:
                pass
            existing_client = None

        try:
            if existing_client:
                if existing_client.channel != target_channel:
                    await existing_client.move_to(target_channel)
            else:
                await target_channel.connect()
        except Exception as exc:
            return False, f"Native voice connection failed: {exc}"

        return True, f"Joined {target_channel.mention}"

    async def _disconnect_native(self, guild):
        vc = guild.voice_client
        if vc and not isinstance(vc, mafic.Player):
            try:
                await vc.disconnect(force=True)
            except TypeError:
                await vc.disconnect()
            except Exception:
                pass

    async def _resolve_query(self, query):
        if "spotify.com" in query and "track" in query:
            try:
                async with aiohttp.ClientSession() as session:
                    async with session.get(query) as response:
                        if response.status == 200:
                            text = await response.text()
                            soup = BeautifulSoup(text, "html.parser")
                            title = soup.title.string if soup.title else ""
                            if title:
                                return title.replace(" | Spotify", "")
            except Exception:
                pass
        return query

    def _resolve_js_runtimes(self):
        configured = os.getenv("YTDLP_JS_RUNTIMES", "").strip()
        if configured:
            runtimes = {}
            for item in configured.split(","):
                candidate = item.strip()
                if not candidate:
                    continue
                name, path = [*candidate.split(":", 1), None][:2]
                runtime_name = name.strip().lower()
                if not runtime_name:
                    continue
                runtime_path = path.strip() if path else shutil.which(runtime_name)
                runtimes[runtime_name] = {"path": runtime_path} if runtime_path else {}
            return runtimes

        runtimes = {}
        for runtime in ("node", "deno", "quickjs", "bun"):
            path = shutil.which(runtime)
            if path:
                runtimes[runtime] = {"path": path}
        return runtimes

    def _native_ytdlp_options(self):
        options = {
            "format": "bestaudio/best",
            "noplaylist": True,
            "quiet": True,
            "default_search": "ytsearch5",
            "source_address": self.ytdlp_source_address,
        }
        if self.ytdlp_proxy:
            options["proxy"] = self.ytdlp_proxy
        if self.ytdlp_js_runtimes:
            options["js_runtimes"] = self.ytdlp_js_runtimes
        if self.ytdlp_remote_components:
            options["remote_components"] = self.ytdlp_remote_components
        if self.ytdlp_player_clients:
            options["extractor_args"] = {
                "youtube": {
                    "player_client": self.ytdlp_player_clients,
                }
            }
        return options

    def _resolve_remote_components(self):
        configured = os.getenv("YTDLP_REMOTE_COMPONENTS", "ejs:github").strip()
        if not configured:
            return []
        return [item.strip() for item in configured.split(",") if item.strip()]

    def _resolve_player_clients(self):
        configured = os.getenv(
            "YTDLP_YOUTUBE_PLAYER_CLIENTS",
            "web,mweb,-web_embedded,-tv"
        ).strip()
        if not configured:
            return []
        return [item.strip() for item in configured.split(",") if item.strip()]

    def _looks_like_url(self, query):
        lowered = query.strip().lower()
        return lowered.startswith("http://") or lowered.startswith("https://")

    async def _extract_native_track_with_options(self, query, ydl_options):
        def _extract():
            ydl = yt_dlp.YoutubeDL(ydl_options)
            try:
                info = ydl.extract_info(query, download=False)
                if "entries" in info:
                    entries = [entry for entry in info["entries"] if entry]
                    if not entries:
                        raise RuntimeError("No search results were returned.")
                    info = entries[0]
                return {
                    "title": info.get("title", query),
                    "stream_url": info["url"],
                    "webpage_url": info.get("webpage_url", query),
                    "query": query,
                }
            finally:
                ydl.close()

        loop = asyncio.get_running_loop()
        return await loop.run_in_executor(None, _extract)

    async def _extract_native_track(self, query):
        resolved_query = await self._resolve_query(query)
        base_options = self._native_ytdlp_options()

        try:
            return await self._extract_native_track_with_options(resolved_query, dict(base_options))
        except Exception as exc:
            error_text = str(exc)
            is_embed_restriction = "Error code: 152" in error_text or "Watch video on YouTube" in error_text
            if self._looks_like_url(resolved_query) or not is_embed_restriction:
                raise

        search_options = dict(base_options)
        search_options["default_search"] = "ytsearch5"

        def _search_candidates():
            ydl = yt_dlp.YoutubeDL(search_options)
            try:
                info = ydl.extract_info(f"ytsearch5:{resolved_query}", download=False)
                return [entry for entry in info.get("entries", []) if entry]
            finally:
                ydl.close()

        loop = asyncio.get_running_loop()
        candidates = await loop.run_in_executor(None, _search_candidates)
        last_error = None

        retry_client_sets = [
            ["web", "mweb", "-web_embedded", "-tv"],
            ["web", "-mweb", "-web_embedded", "-tv"],
        ]

        for entry in candidates:
            entry_url = entry.get("webpage_url") or entry.get("url")
            if not entry_url:
                continue
            for client_set in retry_client_sets:
                retry_options = dict(base_options)
                retry_options["extractor_args"] = {"youtube": {"player_client": client_set}}
                try:
                    return await self._extract_native_track_with_options(entry_url, retry_options)
                except Exception as exc:
                    last_error = exc

        if last_error:
            raise last_error
        raise RuntimeError("No playable native YouTube search result was found.")

    def _native_source(self, track):
        before_options = "-reconnect 1 -reconnect_streamed 1 -reconnect_delay_max 5"
        if self.ytdlp_proxy:
            before_options = f"{before_options} -http_proxy {self.ytdlp_proxy}"

        return discord.PCMVolumeTransformer(
            discord.FFmpegPCMAudio(
                track["stream_url"],
                executable=self.ffmpeg_path,
                before_options=before_options,
                options="-vn",
            )
        )

    async def _native_play(self, interaction, query, allow_fallback):
        success, message = await self._native_join(interaction)
        if not success:
            return False, message

        guild = interaction.guild
        guild_id = guild.id
        try:
            track = await self._extract_native_track(query)
        except Exception as exc:
            runtime_note = ""
            if not self.ytdlp_js_runtimes:
                runtime_note = " No supported yt-dlp JS runtime is configured or installed."
            return False, f"Native track resolution failed: {exc}.{runtime_note}"

        self.native_queues[guild_id].append(track)
        voice_client = guild.voice_client
        if voice_client and not isinstance(voice_client, mafic.Player) and (voice_client.is_playing() or voice_client.is_paused()):
            return True, f"Added **{track['title']}** to queue."

        started, reason = await self._native_play_next(guild, startup_check=True)
        if started:
            self._state(guild_id)["active_backend"] = "native"
            return True, f"Playing **{track['title']}** via native backend."

        if allow_fallback:
            return False, reason

        return False, reason

    async def _native_play_next(self, guild, startup_check=False):
        guild_id = guild.id
        queue = self.native_queues[guild_id]
        voice_client = guild.voice_client
        if not queue or not voice_client or isinstance(voice_client, mafic.Player):
            return False, "Native voice client is unavailable."

        track = queue[0]
        self.native_start_errors[guild_id] = None

        def _after_play(error):
            self.native_start_errors[guild_id] = str(error) if error else None
            asyncio.run_coroutine_threadsafe(self._handle_native_after(guild), self.bot.loop)

        try:
            voice_client.play(self._native_source(track), after=_after_play)
        except Exception as exc:
            return False, f"Native playback failed to start: {exc}"

        if startup_check:
            await asyncio.sleep(2.5)
            if voice_client.is_playing():
                queue.pop(0)
                self.native_current[guild_id] = track
                return True, None
            error = self.native_start_errors.get(guild_id) or "Native playback did not stabilize."
            return False, error

        if voice_client.is_playing():
            queue.pop(0)
            self.native_current[guild_id] = track
            return True, None
        return False, self.native_start_errors.get(guild_id) or "Native playback did not stabilize."

    async def _handle_native_after(self, guild):
        guild_id = guild.id
        self.native_current.pop(guild_id, None)
        voice_client = guild.voice_client
        if not voice_client or isinstance(voice_client, mafic.Player):
            return
        if self._state(guild_id)["active_backend"] != "native":
            return
        if self.native_queues[guild_id]:
            await self._native_play_next(guild, startup_check=False)

    def _schedule_lavalink_retry(self, guild):
        guild_id = guild.id
        existing = self.lavalink_retry_tasks.get(guild_id)
        if existing and not existing.done():
            return

        async def _retry():
            await asyncio.sleep(2)
            await self._lavalink_play_next(guild)

        task = asyncio.create_task(_retry())
        self.lavalink_retry_tasks[guild_id] = task

        def _cleanup(done_task, gid=guild_id):
            if self.lavalink_retry_tasks.get(gid) is done_task:
                self.lavalink_retry_tasks.pop(gid, None)

        task.add_done_callback(_cleanup)

    def _cancel_lavalink_retry(self, guild_id):
        task = self.lavalink_retry_tasks.pop(guild_id, None)
        if task and not task.done():
            task.cancel()

    async def ensure_lavalink_node(self):
        async with self._lavalink_connect_lock:
            if self.lavalink_ready or self._has_lavalink_node():
                self.lavalink_ready = True
                return True

            try:
                await self.lavalink_pool.create_node(
                    host=self.lavalink_host,
                    port=self.lavalink_port,
                    password=self.lavalink_password,
                    label="main",
                    secure=False,
                )
                self.lavalink_ready = True
                print(f"Connected to Lavalink node at {self.lavalink_host}:{self.lavalink_port}")
                return True
            except Exception as exc:
                loop = asyncio.get_running_loop()
                deadline = loop.time() + 5.0
                while loop.time() < deadline:
                    if self.lavalink_ready or self._has_lavalink_node():
                        self.lavalink_ready = True
                        return True
                    await asyncio.sleep(0.25)

                self.lavalink_ready = False
                print(f"Failed to connect Lavalink node: {exc}")
                return False

    async def close(self):
        self.lavalink_ready = False
        try:
            await self.lavalink_pool.close()
        except Exception:
            pass

    def _get_lavalink_player(self, guild):
        voice_client = guild.voice_client
        if isinstance(voice_client, mafic.Player):
            return voice_client
        return None

    async def _fetch_lavalink_tracks(self, player, query):
        search_query = await self._resolve_query(query)
        tracks = await player.fetch_tracks(search_query)
        if tracks:
            return tracks
        if not search_query.startswith("http"):
            tracks = await player.fetch_tracks(f"ytsearch:{search_query}")
        return tracks

    async def _lavalink_wait_connected(self, player, timeout=8.0):
        loop = asyncio.get_running_loop()
        deadline = loop.time() + timeout
        while loop.time() < deadline:
            if player.is_connected() or self._force_mark_player_connected(player):
                return True
            await asyncio.sleep(0.2)
        return player.is_connected() or self._force_mark_player_connected(player)

    def _has_bot_voice_presence(self, player):
        guild = getattr(player, "guild", None)
        channel = getattr(player, "channel", None)
        me = getattr(guild, "me", None) if guild else None
        if not guild or not channel or not me:
            return False
        return any(member.id == me.id for member in channel.members)

    def _force_mark_player_connected(self, player):
        if player.is_connected():
            return True
        if not self._has_bot_voice_presence(player):
            return False
        try:
            player._connected = True
            return True
        except Exception:
            return False

    async def _lavalink_join(self, interaction):
        if not interaction.user.voice or not interaction.user.voice.channel:
            return False, "You are not in a voice channel."

        target_channel = interaction.user.voice.channel
        existing_player = self._get_lavalink_player(interaction.guild)
        if existing_player:
            try:
                if existing_player.channel != target_channel:
                    await existing_player.move_to(target_channel)
                if await self._lavalink_wait_connected(existing_player, timeout=1.5) or self._has_lavalink_node():
                    self.lavalink_ready = True
                    self._state(interaction.guild.id)["active_backend"] = "lavalink"
                    return True, f"Joined {target_channel.mention}"
            except Exception:
                pass

        node_ready = await self.ensure_lavalink_node()
        if not node_ready:
            # Give Lavalink one last short chance right before we fail user-facing join.
            await asyncio.sleep(1.0)
            node_ready = await self.ensure_lavalink_node()
        if not node_ready:
            if existing_player or self._has_lavalink_node():
                self.lavalink_ready = True
            else:
                return False, "Lavalink is still initializing. Try again in 2-3 seconds."

        existing_client = interaction.guild.voice_client
        player = self._get_lavalink_player(interaction.guild)

        if existing_client and not player:
            try:
                await existing_client.disconnect(force=True)
            except Exception:
                pass

        player = self._get_lavalink_player(interaction.guild)
        try:
            if player:
                if player.channel != target_channel:
                    await player.move_to(target_channel)
            else:
                player = await target_channel.connect(cls=mafic.Player)
        except Exception as exc:
            return False, f"Voice connection failed: {exc}"

        if not await self._lavalink_wait_connected(player, timeout=6.0):
            bot_present = self._has_bot_voice_presence(player)
            print(
                "Music ensure: Lavalink voice connection did not stabilize. "
                f"guild={interaction.guild.id} channel={target_channel.id} "
                f"bot_present={bot_present} player_connected={player.is_connected()}"
            )
            if not bot_present:
                try:
                    await player.disconnect(force=True)
                except Exception:
                    pass
                return False, (
                    "Lavalink joined Discord, but the voice connection did not stabilize. "
                    "Try again in a few seconds."
                )

        return True, f"Joined {target_channel.mention}"

    async def _lavalink_play_with_player(self, interaction, player, query):
        track_result = await self._fetch_lavalink_tracks(player, query)
        if not track_result:
            return False, "No playable tracks found for that query."

        tracks = list(track_result.tracks) if isinstance(track_result, mafic.Playlist) else list(track_result)
        queue = self.lavalink_queues[interaction.guild.id]
        if isinstance(track_result, mafic.Playlist):
            queue.extend(tracks)
            started = False
            if not player.current:
                started = await self._lavalink_play_next(interaction.guild)
            playlist_name = track_result.name or "playlist"
            self._state(interaction.guild.id)["active_backend"] = "lavalink"
            if started:
                return True, f"Added {len(tracks)} tracks from **{playlist_name}** to queue. Playback started."
            return True, (
                f"Added {len(tracks)} tracks from **{playlist_name}** to queue. "
                "Waiting for voice connection to stabilize..."
            )

        track = tracks[0]
        queue.append(track)
        started = False
        if not player.current:
            started = await self._lavalink_play_next(interaction.guild)
        self._state(interaction.guild.id)["active_backend"] = "lavalink"
        if started:
            return True, f"Playing **{track.title}** via Lavalink."
        return True, f"Added **{track.title}** to queue. Waiting for voice connection to stabilize..."

    async def _lavalink_play_next(self, guild):
        player = self._get_lavalink_player(guild)
        if not player:
            return False

        if not await self._lavalink_wait_connected(player, timeout=6.0):
            print("Music play_next: player is not connected yet.")
            self._schedule_lavalink_retry(guild)
            return False

        queue = self.lavalink_queues[guild.id]
        while queue:
            track = queue[0]
            try:
                await player.play(track, pause=False)
                queue.pop(0)
                return True
            except mafic.PlayerNotConnected:
                if not await self._lavalink_wait_connected(player, timeout=4.0):
                    print("Music play_next error: The player is not connected to a voice channel.")
                    self._schedule_lavalink_retry(guild)
                    return False
            except Exception as exc:
                print(f"Music play_next error: {exc}")
                queue.pop(0)
        return False

    async def _lavalink_play(self, interaction, query):
        join_success, join_message = await self._lavalink_join(interaction)
        if not join_success:
            return False, join_message

        player = self._get_lavalink_player(interaction.guild)
        if not player:
            return False, join_message
        return await self._lavalink_play_with_player(interaction, player, query)
