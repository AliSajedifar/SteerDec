package org.mono2micro.parser.intake;

import com.fasterxml.jackson.databind.ObjectMapper;
import java.nio.file.*;
import java.util.*;
import org.mono2micro.parser.scope.*;
import org.mono2micro.parser.frontend.jdt.JdtFrontendProvider;

/** Generic invocation bridge to the pinned producer's metadata-only intake. */
public class PrepareCheckout {
 public static void main(String[] args) throws Exception {
  var json=new ObjectMapper();var c=json.readTree(Path.of(args[0]).toFile());
  Path base=Path.of(c.path("out").asText());
  List<SourceRootSpec> roots=new ArrayList<>();
  for(var r:c.path("roots"))roots.add(new SourceRootSpec(r.path("path").asText(),SourceRole.valueOf(r.path("role").asText())));
  List<String> exclusions=new ArrayList<>();for(var e:c.path("exclusions"))exclusions.add(e.asText());
  var direct=json.treeToValue(c.path("direct_maven"),PinnedMavenExecution.class);
  var request=new RepositoryIntakeRequest(Path.of(c.path("checkout").asText()),c.path("repository_key").asText(),
   c.path("commit").asText(),c.path("build_descriptor").asText(),new SourceScope(roots,exclusions,"UTF-8"),
   new IntakeEnvironmentControls(Path.of(c.path("java_home").asText()),base.resolve("m2"),base.resolve("home"),"en-US","UTC","UTF-8",240000,false,direct));
  var result=new RealProjectIntake().inspect(request,base.resolve("metadata-work"));
  new IntakeArtifactWriter().write(base.resolve("intake"),request,result);
  var rules=new ArrayList<ScopeRule>();
  for(var r:roots)rules.add(new ScopeRule(r.path(),ScopeInclusion.INCLUDED,r.role(),"Owner-adopted application root; authored source retained"));
  for(var e:exclusions)rules.add(new ScopeRule(e,ScopeInclusion.EXCLUDED,SourceRole.UNKNOWN,"Owner-declared excluded path"));
  var scope=new ScopeManifest("additional-java-engineering-v1",rules);
  json.writerWithDefaultPrettyPrinter().writeValue(base.resolve("scope.json").toFile(),scope);
  var descriptor=new JdtFrontendProvider().descriptor();
  json.writerWithDefaultPrettyPrinter().writeValue(base.resolve("jdt-artifacts.json").toFile(),Map.of("descriptor",descriptor,"descriptor_hash",descriptor.descriptorHash()));
  json.writerWithDefaultPrettyPrinter().writeValue(base.resolve("jvm.json").toFile(),Map.of("java_home",System.getProperty("java.home"),"java_version",Runtime.version().toString(),"distribution",System.getProperty("java.vendor")));
  System.out.println("FRESH_METADATA_READY files="+result.result().sourceInventory().entries().size());
 }
}
