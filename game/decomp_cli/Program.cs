using System;
using System.Collections.Generic;
using System.Diagnostics;
using System.Globalization;
using System.IO;
using System.Linq;
using Decomp.Core;
using Decomp.Core.Operators;

namespace DecompCli
{
    internal static class Program
    {
        private static int Main(string[] args)
        {
            ThreadCulture();
            if (args.Length < 2)
            {
                Console.Error.WriteLine("Usage: DecompCli <input_module_dir> <output_py_dir>");
                return 1;
            }

            var input = args[0].TrimEnd('\\', '/');
            var output = args[1].TrimEnd('\\', '/');
            if (!Directory.Exists(input))
            {
                Console.Error.WriteLine("Missing input: " + input);
                return 1;
            }
            Directory.CreateDirectory(output);

            Common.InputPath = input;
            Common.OutputPath = output;
            Common.SelectedMode = Mode.WarbandScriptEnhancer450;
            Common.NeedId = true;

            Console.WriteLine("Decompile Litdum txt -> py");
            Console.WriteLine("IN  " + input);
            Console.WriteLine("OUT " + output);
            Console.WriteLine("Mode WSE 4.5.6 / WB 1.171 ops");

            var sw = Stopwatch.StartNew();
            InitializeOpCodes();
            InitializeModuleData();
            ProcessFullModule();
            Console.WriteLine("Done in {0:F1}s", sw.Elapsed.TotalSeconds);
            return 0;
        }

        private static void ThreadCulture()
        {
            var c = CultureInfo.GetCultureInfo(1033);
            System.Threading.Thread.CurrentThread.CurrentCulture = c;
            System.Threading.Thread.CurrentThread.CurrentUICulture = c;
        }

        private static void InitializeOpCodes()
        {
            var opCodes = new Dictionary<int, Operator>();
            foreach (var op in Operator.GetCollection(Common.SelectedMode))
                opCodes[op.Code] = op;
            Common.Operators = opCodes;
        }

        private static void InitializeModuleData()
        {
            Console.WriteLine("init scripts");
            Common.Procedures = Scripts.Initialize();
            Console.WriteLine("init quick_strings");
            Common.QuickStrings = QuickStrings.Initialize();
            Common.Strings = Strings.Initialize();
            Common.Items = Text.GetFirstStringFromFile(Common.InputPath + @"\item_kinds1.txt") == "itemsfile version 2"
                ? Decomp.Core.Vanilla.Items.GetIdFromFile(Common.InputPath + @"\item_kinds1.txt")
                : Items.Initialize();
            Common.Troops = Text.GetFirstStringFromFile(Common.InputPath + @"\troops.txt") == "troopsfile version 1"
                ? Decomp.Core.Vanilla.Troops.GetIdFromFile(Common.InputPath + @"\troops.txt")
                : Troops.Initialize();
            Common.Factions = Factions.Initialize();
            Common.Quests = Quests.Initialize();
            Common.PTemps = PartyTemplates.Initialize();
            Common.Parties = Parties.Initialize();
            Common.Menus = Menus.Initialize();
            Common.Sounds = Sounds.Initialize();
            Common.Skills = Skills.Initialize();
            Common.Meshes = Meshes.Initialize();
            Common.Variables = Scripts.InitializeVariables();
            Common.DialogStates = Dialogs.Initialize();
            Common.Scenes = Scenes.Initialize();
            Common.MissionTemplates = MissionTemplates.Initialize();
            Common.ParticleSystems = ParticleSystems.Initialize();
            Common.SceneProps = SceneProps.Initialize();
            Common.MapIcons = MapIcons.Initialize();
            Common.Presentations = Presentations.Initialize();
            Common.Tableaus = TableauMaterials.Initialize();
            Common.Animations = Animations.Initialize();
            Common.Music = Music.Initialize();
            Common.Skins = Skins.Initialize();
            Common.InfoPages = InfoPages.Initialize();
            Console.WriteLine("init ok  scripts={0} menus={1} troops={2} items={3}",
                Common.Procedures.Count, Common.Menus.Count, Common.Troops.Count, Common.Items.Count);
        }

        private static void ProcessFullModule()
        {
            var vars = Path.Combine(Common.InputPath, "variables.txt");
            if (File.Exists(vars))
                File.Copy(vars, Path.Combine(Common.OutputPath, "variables.txt"), true);

            Win32FileWriter.WriteAllText(
                Path.Combine(Common.OutputPath, "module_constants.py"),
                Header.Standard + Common.ModuleConstantsText);

            string[] files =
            {
                "actions.txt", "conversation.txt", "factions.txt", "info_pages.txt", "item_kinds1.txt",
                "map_icons.txt", "menus.txt", "meshes.txt", "mission_templates.txt", "music.txt",
                "particle_systems.txt", "parties.txt", "party_templates.txt", "postfx.txt",
                "presentations.txt", "quests.txt", "scene_props.txt", "scenes.txt", "scripts.txt",
                "simple_triggers.txt", "skills.txt", "skins.txt", "sounds.txt", "strings.txt",
                "tableau_materials.txt", "triggers.txt", "troops.txt"
            };

            foreach (var f in files)
            {
                Console.WriteLine("file " + f);
                ProcessFile(f);
            }

            var data = Path.Combine(Common.InputPath, "Data");
            if (!Directory.Exists(data))
                return;
            var saved = Common.InputPath;
            Common.InputPath = data;
            foreach (var f in new[] { "flora_kinds.txt", "ground_specs.txt", "skyboxes.txt" })
            {
                if (!File.Exists(Path.Combine(data, f)))
                    continue;
                Console.WriteLine("data " + f);
                ProcessFile(f);
            }
            Common.InputPath = saved;
        }

        private static void ProcessFile(string strFileName)
        {
            var path = Path.Combine(Common.InputPath, strFileName);
            if (!File.Exists(path))
            {
                Console.WriteLine("  skip missing " + strFileName);
                return;
            }

            var fInput = new Text(path);
            var strFirstString = fInput.GetString();
            fInput.Close();
            if (strFirstString == null)
            {
                Console.WriteLine("  empty " + strFileName);
                return;
            }
            var bFirstNumber = Int32.TryParse(strFirstString, out _);

            if (strFirstString == "scriptsfile version 1") Scripts.Decompile();
            else if (strFirstString == "triggersfile version 1") Triggers.Decompile();
            else if (strFirstString == "simple_triggers_file version 1") SimpleTriggers.Decompile();
            else if (strFirstString == "dialogsfile version 2") Dialogs.Decompile();
            else if (strFirstString == "dialogsfile version 1") Decomp.Core.Vanilla.Dialogs.Decompile();
            else if (strFirstString == "menusfile version 1") Menus.Decompile();
            else if (strFirstString == "factionsfile version 1") Factions.Decompile();
            else if (strFirstString == "infopagesfile version 1") InfoPages.Decompile();
            else if (strFirstString == "itemsfile version 3") Items.Decompile();
            else if (strFirstString == "itemsfile version 2") Decomp.Core.Vanilla.Items.Decompile();
            else if (strFirstString == "map_icons_file version 1") MapIcons.Decompile();
            else if (strFirstString == "missionsfile version 1") MissionTemplates.Decompile();
            else if (strFirstString == "particle_systemsfile version 1") ParticleSystems.Decompile();
            else if (strFirstString == "partiesfile version 1") Parties.Decompile();
            else if (strFirstString == "partytemplatesfile version 1") PartyTemplates.Decompile();
            else if (strFirstString == "postfx_paramsfile version 1") Postfx.Decompile();
            else if (strFirstString == "presentationsfile version 1") Presentations.Decompile();
            else if (strFirstString == "questsfile version 1") Quests.Decompile();
            else if (strFirstString == "scene_propsfile version 1") SceneProps.Decompile();
            else if (strFirstString == "scenesfile version 1") Scenes.Decompile();
            else if (strFirstString == "skins_file version 1") Skins.Decompile();
            else if (strFirstString == "soundsfile version 3") Sounds.Decompile();
            else if (strFirstString == "soundsfile version 2") Decomp.Core.Vanilla.Sounds.Decompile();
            else if (strFirstString == "stringsfile version 1") Strings.Decompile();
            else if (strFirstString == "troopsfile version 2") Troops.Decompile();
            else if (strFirstString == "troopsfile version 1") Decomp.Core.Vanilla.Troops.Decompile();
            else if (bFirstNumber && strFileName == "tableau_materials.txt") TableauMaterials.Decompile();
            else if (bFirstNumber && strFileName == "skills.txt") Skills.Decompile();
            else if (bFirstNumber && strFileName == "music.txt") Music.Decompile();
            else if (bFirstNumber && strFileName == "actions.txt") Animations.Decompile();
            else if (bFirstNumber && strFileName == "meshes.txt") Meshes.Decompile();
            else if (bFirstNumber && strFileName == "flora_kinds.txt") Flora.Decompile();
            else if (strFileName == "ground_specs.txt") GroundSpecs.Decompile();
            else if (bFirstNumber && strFileName == "skyboxes.txt") Skyboxes.Decompile();
            else Console.WriteLine("  unknown format: " + strFirstString);
        }
    }
}
