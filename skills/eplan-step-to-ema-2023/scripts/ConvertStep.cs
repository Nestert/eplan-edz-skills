// Licensed EPLAN 2023 offline API application. Compile with convert-step.ps1.
using System;
using System.Collections.Specialized;
using System.IO;
using System.Runtime.CompilerServices;
using Eplan.EplApi.Starter;
using Eplan.EplApi.System;
using Eplan.EplApi.Base;
using Eplan.EplApi.DataModel;
using Eplan.EplApi.HEServices;

internal static class ConvertStep {
    [STAThread]
    static int Main(string[] args) {
        try {
            if (args.Length != 4) throw new ArgumentException("ProductBin Project Step OutputEma");
            var resolver = new AssemblyResolver();
            resolver.SetEplanBinPath(args[0]);
            resolver.PinToEplan();
            Run(resolver.GetEplanBinPath(), args[1], args[2], args[3]);
            GC.KeepAlive(resolver);
            return 0;
        } catch (Exception e) { Console.Error.WriteLine(e); return 1; }
    }

    // Delay loading all EPLAN assemblies except Starter until the resolver is pinned.
    [MethodImpl(MethodImplOptions.NoInlining)]
    static void Run(string bin, string projectFile, string input, string output) {
        if (File.Exists(output)) throw new IOException("Output already exists");
        var app = new EplApplication();
        app.EplanBinFolder = bin;
        app.Init("");
        try {
            using (var locking = new LockingStep()) {
                var project = new ProjectManager().OpenProject(projectFile);
                if (project == null) throw new IOException("Could not open conversion project");
                try {
                    string stem = "EDZ_" + Guid.NewGuid().ToString("N");
                    string stage = Path.Combine(Path.GetTempPath(), stem + Path.GetExtension(input));
                    string macroDir = PathMap.SubstitutePath("$(MD_MACROS)");
                    if (!Path.IsPathRooted(macroDir) || !Directory.Exists(macroDir))
                        throw new IOException("EPLAN macro directory not resolved");
                    string native = Path.Combine(macroDir, stem + ".ema");
                    if (File.Exists(native)) throw new IOException("Macro name collision");
                    File.Copy(input, stage, false);
                    try {
                        if (!new Masterdata().GenerateMacrosFrom3DData(project, new StringCollection {stage})
                            || !File.Exists(native) || new FileInfo(native).Length == 0)
                            throw new IOException("Pro Panel did not generate an EMA");
                        File.Copy(native, output, false);
                    } finally {
                        if (File.Exists(native)) File.Delete(native);
                        File.Delete(stage);
                    }
                } finally { project.Close(); }
            }
        } finally { app.Exit(); }
    }
}
