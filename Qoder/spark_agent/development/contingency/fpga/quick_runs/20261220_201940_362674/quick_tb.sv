`timescale 1ns/1ps
module quick_tb;
reg clk=0,rst=1,start=0;reg [7:0] flags; reg [255:0] world;reg [31:0] randoms;reg flicker;reg [6:0] idx;wire done;wire [47:0] out;
learn dut(clk,rst,start,flags,world,randoms,flicker,idx,done,out);
always #1 clk=~clk;
integer n=0,fd,logfd,planfd,extra=0;
// Invalid combinations and stale revisions must not change config or activity.
task reject(input [31:0] bad,input [15:0] version);
 reg [31:0] old,age;reg [15:0] rev,epoch;
 begin
  old=dut.settings;age=dut.life_steps;rev=dut.revision;epoch=dut.births;
  flags=8'h98;world={176'd0,version,bad,32'h31474643};idx=0;start=1;
  @(negedge clk);start=0;while(!done)@(negedge clk);
  if(out!==48'h009831474643||old!==dut.settings||age!==dut.life_steps||rev!==dut.revision||epoch!==dut.births)
   $fatal(1,"invalid configuration accepted");
 end
endtask
initial begin
 planfd=$fopen("resident.count","r");
 if(planfd)begin
  if($fscanf(planfd,"%d",extra)!=1||extra<=0||extra%128!=0)$fatal(1,"page count");
  $fclose(planfd);
 end
 fd=$fopen("vectors.in","r"); logfd=$fopen("trajectory.hex","w");if(!fd||!logfd)$fatal(1,"files");
 repeat(3)@(negedge clk);rst=0;
 while($fscanf(fd,"%h %h %h %d\n",flags,world,randoms,flicker)==4)begin
  idx=n%128;start=1;@(negedge clk);start=0;while(!done)@(negedge clk);
  if(^out===1'bx)$fatal(1,"unknown field at %0d",n);
  $fdisplay(logfd,"%012h",out);n=n+1;
 end
 if(n!=24064+extra)$fatal(1,"incomplete %d",n);
 if(extra)begin
  reject(32'h03030203,dut.revision); // gain
  reject(32'h03030001,dut.revision); // confidence
  reject(32'h03000201,dut.revision); // attempts
  reject(32'h04030201,dut.revision); // cooldown
  reject(32'h03030201,dut.revision-1'b1);
  $display("PASS CFG1 %0d, rejected four invalid fields and stale revision",extra);
 end
 $fclose(logfd);$display("PASS RTL 24064");$finish;end
initial #500000000 $fatal(1,"timeout");
endmodule
`default_nettype wire
