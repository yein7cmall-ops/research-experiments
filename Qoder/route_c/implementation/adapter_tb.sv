`timescale 1ns/1ps
`default_nettype none
// Page-level verification, not serial transport. No physical ports used.
module adapter_tb;
reg clk=0,rst=1,start=0;
reg [7:0] flags;
reg [6:0] idx;
reg [255:0] payload;
wire done;wire [47:0] word;
integer i,j,received=0;
reg [47:0] header;reg [15:0] old_phase;
reg [4095:0] weights,observed;
reg [15:0] stimulus;
always #10 clk=!clk;
learn dut(.clk(clk),.rst(rst),.start(start),.flags(flags),.world(payload),.randoms(32'd0),.flicker(1'b0),.index(idx),.done(done),.result(word));
task automatic issue(input [7:0] op,input [31:0] data,input [6:0] index);
 integer cycles;
 begin
  start=1;idx=index;flags=op;payload=data;@(negedge clk);start=0;cycles=0;
  while(!done && cycles<50000)begin @(negedge clk);cycles=cycles+1;end
  if(done!==1 || (^word)===1'bx)$fatal(1,"response missing, op=%h i=%d",op,idx);
  received=received+1;
 end
endtask
task automatic command(input [7:0] op,input [31:0] data);
 begin
  issue(op,data,0);header=word;
  if(header[47:24]!=={16'h5243,op} || header[2])$fatal(1,"command failed %h %h",op,header);
 end
endtask
task automatic snapshot;
 integer k;
 begin
  command(8'hc3,0);if(header[0]!==1 || header[1]!==0)$fatal(1,"not quiescent");
  issue(8'hc3,0,1);old_phase=word[15:0];
  for(k=0;k<85;k=k+1)begin issue(8'hc3,0,16+k);observed[k*48+:48]=word;end
  issue(8'hc3,0,101);observed[4095:4080]=word[15:0];
  if(word[47:16]!==0)$fatal(1,"padding");
  for(k=0;k<256;k=k+1)if(observed[16*k+:16]!==dut.agent.nn.w[k])$fatal(1,"wrong weight %d",k);
  issue(8'hc3,0,1);if(word[15:0]!==old_phase)$fatal(1,"read advanced phase");
 end
endtask
task automatic edge_in(input [15:0] src,input [15:0] dst);
 begin
  command(8'hc1,{7'd0,1'b0,5'd24,1'b0,src,2'd0});
  if(!header[1] || header[4])$fatal(1,"observation error");
  command(8'hc2,dst);
  if(!header[0] || header[9])$fatal(1,"unexpected observation write");
 end
endtask
initial begin
 repeat(4)@(negedge clk);rst=0;repeat(1100)@(negedge clk);
 command(8'hc0,0);snapshot();if(observed!==0)$fatal(1,"initial weights");
 issue(8'hc2,1,0);if(word!==48'hbad0bad0bad0)$fatal(1,"early feedback");
 for(i=0;i<6;i=i+1)begin
  command(8'hc1,{7'd0,1'b0,5'd24,1'b0,16'h3333,2'd1});
  if(header[1]!==1 || header[4]!==1)$fatal(1,"expected committed action");
  // The read path must be closed before feedback. Hardware choice determines successor.
  issue(8'hc1,0,16);if(word!==0)$fatal(1,"pending read");
  issue(8'hc0,16'h40a6,0);if(word!==48'hbad0bad0bad0)$fatal(1,"pending reset");
  command(8'hc2,header[5]?16'h00f0:16'h000f);
  if(!header[0] || header[9])$fatal(1,"not a frozen exploration");
 end
 snapshot();if(observed!==0)$fatal(1,"unrequested learning");
 for(i=0;i<3;i=i+1)begin edge_in(16'h333c,16'h0f00);edge_in(16'hccc3,16'hf000);end
 for(i=0;i<12;i=i+1)begin
  stimulus=i%2==0?16'h333c:16'hccc3;
  command(8'hc1,{7'd0,1'b0,5'd24,(i%4<2),stimulus,2'd2});
  if(header[1] && header[4])command(8'hc2,(i%2==0)?32'h10000:0);
  else if(!header[6])$fatal(1,"calibration decision");
 end
 snapshot();if(observed===0)$fatal(1,"missing plasticity");weights=observed;
 for(i=0;i<3;i=i+1)begin edge_in(16'h000f,16'h0f00);edge_in(16'h00f0,16'hf000);end
 command(8'hc1,{7'd0,1'b0,5'd24,1'b1,16'h3333,2'd3});
 if(!header[3] || !header[4] || header[8] || header[9])$fatal(1,"invalid test");
 issue(8'hc1,0,2);if(word[31:0]!==32'd15360)$fatal(1,"left does not match fixed baseline");
 issue(8'hc1,0,3);if(word[31:0]!==-32'sd11520)$fatal(1,"right does not match fixed baseline");
 snapshot();if(observed!==weights)$fatal(1,"frozen readback mismatch");
 issue(8'hc1,32'd4,0);if(word!==48'hbad0bad0bad0)$fatal(1,"sealed state reopened");
 $display("PASS: CX3 page adapter; %0d word transactions; readback x256; matched baseline only",received);$finish;
end
initial begin #30000000;$fatal(1,"timeout");end
endmodule
`default_nettype wire
