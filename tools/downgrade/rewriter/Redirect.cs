using System;
using System.Collections.Generic;
using System.Linq;
using Mono.Cecil;
using Mono.Cecil.Cil;

// Crow Country's call redirects, with vita-port-kit's rewriter/Redirect.cs (RedirectMembers calls PortRedirect on each
// instruction before its own rules).
// Part of the assembly rewriter; see DowngradeAssemblies.cs.
partial class DowngradeAssemblies
{
    // Save paths: CrowCountrySave's relative "Saves" folder, which counts apart from persistentDataPath (I2
    // Localization, SmoothSave and three screenshot actions call persistentDataPath too, so its sites would hide a
    // miss in CrowCountrySave: saves written to the read-only app folder on the PS Vita). See CrowCompat Saves.
    // OuterType: the literals may sit in one of the class's lambdas or iterators.
    static partial void PortRedirect(ModuleDefinition module, TypeDefinition type, MethodDefinition method, Instruction instruction,
                                     ref bool handled)
    {
        var literal = instruction.Operand as string;
        if (instruction.OpCode != OpCodes.Ldstr || (literal != "Saves" && literal != "Saves/") ||
            OuterType(type).FullName != "com.sfbgames.playmaker.CrowCountrySave")
            return;
        string name = literal == "Saves" ? "Folder" : "Prefix";
        instruction.OpCode = OpCodes.Call;
        instruction.Operand = module.ImportReference(compat["CrowCompat.Saves"].Methods.First(m => m.Name == name));
        Count("redirect CrowCountrySave Saves literals", 1);
        handled = true;
    }
}
