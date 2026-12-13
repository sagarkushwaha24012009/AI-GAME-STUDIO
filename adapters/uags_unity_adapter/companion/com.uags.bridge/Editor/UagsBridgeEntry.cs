using System;
using System.IO;
using UnityEditor;
using UnityEditor.Build.Reporting;
using UnityEngine;

namespace Uags.Bridge
{
    public static class UagsBridgeEntry
    {
        public static void Run()
        {
            var args = Environment.GetCommandLineArgs();
            string action = GetArg(args, "-uagsAction") ?? "validate_bridge";
            string resultJson = GetArg(args, "-uagsResultJson") ?? "uags_bridge_result.json";
            string outputPath = GetArg(args, "-uagsOutputPath") ?? "Builds/Player.exe";

            Debug.Log("[UAGS_MARKER:BRIDGE_STARTED] action=" + action);
            bool ok = false;
            string detail = "";

            try
            {
                if (action == "build")
                {
                    var scenes = EditorBuildSettingsScene.GetActiveSceneList(EditorBuildSettings.scenes);
                    var opts = new BuildPlayerOptions
                    {
                        scenes = scenes,
                        locationPathName = outputPath,
                        target = EditorUserBuildSettings.activeBuildTarget,
                        options = BuildOptions.None
                    };
                    var report = BuildPipeline.BuildPlayer(opts);
                    ok = report.summary.result == BuildResult.Succeeded;
                    detail = report.summary.result.ToString();
                }
                else
                {
                    ok = true;
                    detail = "Bridge validated inside Unity " + Application.unityVersion;
                }
            }
            catch (Exception ex)
            {
                ok = false;
                detail = ex.Message;
            }

            Directory.CreateDirectory(Path.GetDirectoryName(Path.GetFullPath(resultJson)) ?? ".");
            string payload = "{\"ok\":" + (ok ? "true" : "false") +
                             ",\"action\":\"" + Escape(action) + "\"" +
                             ",\"unityVersion\":\"" + Escape(Application.unityVersion) + "\"" +
                             ",\"detail\":\"" + Escape(detail) + "\"}";
            File.WriteAllText(resultJson, payload);
            Debug.Log("[UAGS_MARKER:BRIDGE_FINISHED] ok=" + ok);
            EditorApplication.Exit(ok ? 0 : 1);
        }

        private static string GetArg(string[] args, string key)
        {
            for (int i = 0; i < args.Length - 1; i++)
                if (args[i] == key) return args[i + 1];
            return null;
        }

        private static string Escape(string s) =>
            (s ?? "").Replace("\\", "\\\\").Replace("\"", "\\\"");
    }
}
